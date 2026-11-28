"""TOML configuration with defaults, environment overrides and flags.

Precedence is defaults, then the file, then the environment, then command line
flags. Unknown keys in the file are reported instead of silently ignored: a
misspelt timeout that never applies is a failure that only shows up later as a
hang.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

APP = "localscout"
ENV_PREFIX = "LOCALSCOUT_"
DEFAULT_PATH = Path.home() / ".config" / APP / "config.toml"

KNOWN = {
    "llm": {"api_base", "model", "api_key", "timeout", "max_tokens"},
    "search": {"max_sources", "scan", "max_chars", "lang", "region",
               "workers", "fetch_timeout", "max_bytes", "per_host"},
    "sources": {"enabled"},
}

SOURCE_NAMES = ("ddg", "bing", "gnews", "wikipedia")


class ConfigError(Exception):
    """Configuration missing, unreadable or invalid."""


@dataclass(frozen=True)
class LlmConfig:
    api_base: str = "http://127.0.0.1:8080/v1"
    model: str = "local-model"
    api_key: str = ""
    timeout: float = 120.0
    max_tokens: int = 900

    @property
    def completions_url(self) -> str:
        return self.api_base.rstrip("/") + "/chat/completions"


@dataclass(frozen=True)
class SearchConfig:
    max_sources: int = 3
    scan: int = 10
    max_chars: int = 2000
    lang: str = "auto"
    region: str = "auto"
    workers: int = 4
    fetch_timeout: float = 15.0
    max_bytes: int = 3_000_000
    per_host: int = 2


@dataclass(frozen=True)
class SourcesConfig:
    enabled: tuple[str, ...] = SOURCE_NAMES


@dataclass(frozen=True)
class Config:
    llm: LlmConfig = field(default_factory=LlmConfig)
    search: SearchConfig = field(default_factory=SearchConfig)
    sources: SourcesConfig = field(default_factory=SourcesConfig)
    path: Path | None = None

    def with_overrides(self, **overrides) -> "Config":
        """Apply flag overrides passed as ``llm__model=value`` style keys."""
        sections = {}
        for key, value in overrides.items():
            if value is None:
                continue
            section, _, name = key.partition("__")
            if section not in KNOWN or name not in KNOWN[section]:
                raise ConfigError(f"unknown override {key}")
            sections.setdefault(section, {})[name] = _coerce(section, name, value)
        if not sections:
            return self
        parts = {}
        for section, values in sections.items():
            current = getattr(self, section)
            parts[section] = replace(current, **values)
        return replace(self, **parts)


def _coerce(section: str, key: str, raw):
    if section == "sources" and key == "enabled":
        if isinstance(raw, str):
            raw = [v.strip() for v in raw.split(",") if v.strip()]
        if not isinstance(raw, (list, tuple)):
            raise ConfigError("sources.enabled must be a list")
        names = tuple(str(v).strip().lower() for v in raw)
        bad = [n for n in names if n not in SOURCE_NAMES]
        if bad:
            raise ConfigError(f"unknown source(s): {', '.join(bad)}")
        return names
    if section == "search" and key in ("max_sources", "scan", "max_chars",
                                       "workers", "per_host"):
        return int(raw)
    if section == "search" and key in ("fetch_timeout",):
        return float(raw)
    if section == "search" and key == "max_bytes":
        return int(raw)
    if section == "llm" and key == "timeout":
        return float(raw)
    if section == "llm" and key == "max_tokens":
        return int(raw)
    return str(raw)


def _apply(config: Config, section: str, key: str, raw) -> Config:
    value = _coerce(section, key, raw)
    return replace(config, **{section: replace(getattr(config, section), **{key: value})})


def load(path: Path | None = None) -> Config:
    config = Config()
    target = Path(path).expanduser() if path else DEFAULT_PATH
    if target.is_file():
        try:
            with open(target, "rb") as handle:
                data = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"cannot read {target}: {exc}") from exc
        for section, values in data.items():
            if section not in KNOWN:
                raise ConfigError(f"unknown section [{section}] in {target}")
            if not isinstance(values, dict):
                raise ConfigError(f"[{section}] must be a table in {target}")
            for key, raw in values.items():
                if key not in KNOWN[section]:
                    raise ConfigError(f"unknown key {section}.{key} in {target}")
                config = _apply(config, section, key, raw)
        config = replace(config, path=target)
    else:
        config = replace(config, path=None)

    for section, keys in KNOWN.items():
        for key in keys:
            env = os.environ.get(f"{ENV_PREFIX}{section.upper()}_{key.upper()}")
            if env not in (None, ""):
                config = _apply(config, section, key, env)
    return config
