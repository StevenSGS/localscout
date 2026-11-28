"""Shared HTTP helpers for the source modules.

All network access goes through :func:`fetch` so that timeouts and byte caps are
applied in one place. No module builds its own urlopen call.
"""

from __future__ import annotations

import gzip
import urllib.error
import urllib.parse
import urllib.request
import zlib
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")
# Wikimedia rejects browser user agents from non-browser clients, so its API is
# called with an identifying one instead.
WIKI_USER_AGENT = "localscout/1.0 (+https://github.com/StevenSGS/localscout)"
ACCEPT_LANGUAGE = "es-ES,es;q=0.9,en;q=0.8"
CHUNK = 65536


class FetchError(Exception):
    """Request failed or the body could not be decoded."""


def _decode_body(raw: bytes, encoding: str) -> bytes:
    if encoding == "gzip":
        return gzip.decompress(raw)
    if encoding == "deflate":
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


WIKI_HOSTS = ("wikipedia.org", "wikimedia.org", "wikidata.org")


def agent_for(url: str) -> str:
    """Wikimedia rejects a browser user agent coming from a non-browser."""
    host = urllib.parse.urlparse(url).netloc.lower()
    if any(host.endswith(suffix) or host.endswith("." + suffix) for suffix in WIKI_HOSTS):
        return WIKI_USER_AGENT
    return USER_AGENT


def fetch(url: str, *, timeout: float, max_bytes: int, data: bytes | None = None,
          accept: str | None = None, agent: str | None = None) -> bytes:
    """Download at most ``max_bytes`` of a URL and return the decoded body."""
    headers = {"User-Agent": agent or agent_for(url), "Accept-Language": ACCEPT_LANGUAGE}
    if accept:
        headers["Accept"] = accept
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            buffer = bytearray()
            while len(buffer) < max_bytes:
                block = response.read(CHUNK)
                if not block:
                    break
                buffer.extend(block)
            encoding = (response.headers.get("Content-Encoding") or "").lower().strip()
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
        raise FetchError(str(exc)) from exc
    try:
        return _decode_body(bytes(buffer), encoding)
    except (OSError, zlib.error) as exc:
        raise FetchError(f"cannot decode body from {url}: {exc}") from exc


def decode(body: bytes, charset: str | None = None) -> str:
    for candidate in (charset, "utf-8", "latin-1"):
        if not candidate:
            continue
        try:
            return body.decode(candidate, "strict")
        except (UnicodeDecodeError, LookupError):
            continue
    return body.decode("utf-8", "replace")


def quote(text: str) -> str:
    return urllib.parse.quote(text)


def form(values: dict) -> bytes:
    return urllib.parse.urlencode(values).encode("utf-8")


def urlencode(values: dict) -> str:
    return urllib.parse.urlencode(values)
