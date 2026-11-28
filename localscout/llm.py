"""Client for an OpenAI-compatible chat completions endpoint.

Standard library only: urllib and json. Every failure mode (down, slow, HTTP
error, malformed body) surfaces as :class:`LlmUnavailable` or an empty string so
the caller can fall back to the extractive path instead of aborting.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from .config import LlmConfig

ERROR_BODY = 4096


class LlmUnavailable(Exception):
    """The endpoint cannot be reached or refuses the request."""


def parse_json_object(text: str) -> dict:
    """Recover a JSON object from arbitrary model output.

    Models wrap JSON in fences or prose often enough that a bare ``json.loads``
    fails on output that is otherwise usable. The greedy brace search is the
    last resort and deliberately not recursive.
    """
    if not text:
        return {}
    stripped = text.strip()
    stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
    stripped = re.sub(r"\s*```$", "", stripped).strip()
    for candidate in (stripped,):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        return value if isinstance(value, dict) else {}
    match = re.search(r"\{.*\}", stripped, re.S)
    if match:
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}
        return value if isinstance(value, dict) else {}
    return {}


class Llm:
    """Minimal chat client. ``available`` never raises."""

    def __init__(self, config: LlmConfig, verbose=None):
        self.config = config
        self.verbose = verbose or (lambda _msg: None)
        self.usage: list[dict] = []

    def available(self) -> bool:
        url = self.config.api_base.rstrip("/") + "/models"
        request = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                response.read(ERROR_BODY)
            return True
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def chat(self, messages: list[dict], *, max_tokens: int | None = None,
             temperature: float = 0.2, schema: dict | None = None) -> str:
        payload = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": max_tokens or self.config.max_tokens,
            "temperature": temperature,
        }
        if schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "out", "strict": True, "schema": schema},
            }
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(self.config.completions_url, data=body,
                                        headers=self._headers(), method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read(ERROR_BODY).decode("utf-8", "replace")
            raise LlmUnavailable(f"HTTP {exc.code}: {detail[:200]}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LlmUnavailable(str(exc)) from exc
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            raise LlmUnavailable("response is not JSON") from exc
        usage = data.get("usage") or {}
        if isinstance(usage, dict):
            self.usage.append({k: v for k, v in usage.items() if isinstance(v, int)})
        choices = data.get("choices") or [{}]
        message = (choices[0] or {}).get("message") or {}
        content = message.get("content") or message.get("reasoning_content") or ""
        return str(content).strip()

    def total_tokens(self) -> tuple[int, int]:
        prompt = sum(u.get("prompt_tokens", 0) for u in self.usage)
        completion = sum(u.get("completion_tokens", 0) for u in self.usage)
        return prompt, completion
