"""Scoring, URL normalisation and de-duplication of search candidates.

Ranking is heuristic on purpose: it runs before any model is involved, so the
extractive mode produces the same ordering a synthesis run would start from.
"""

from __future__ import annotations

import base64
import urllib.parse

JUNK = (
    "pinterest.", "quora.", "tiktok.", "facebook.com", "instagram.com",
    "x.com/", "twitter.com", "doubleclick.", "adservice.", "ads.",
)

TRUST = (
    "wikipedia.org", "wikimedia.org", "bbc.com", "bbc.co.uk", "reuters.com",
    "apnews.com", "afp.com", "elpais.com", "nytimes.com", "theguardian.com",
    "cnn.com", "dw.com", "aljazeera.com", "europapress.es", "efe.com",
    "elmundo.es", "clarin.com", "nature.com", "science.org", "nasa.gov",
    "who.int", "un.org", "worldbank.org", "imf.org", "arxiv.org", "acm.org",
    "ieee.org", "mit.edu", "stanford.edu", "developer.mozilla.org",
    "stackoverflow.com", "github.com", "docs.python.org", "python.org",
    "kernel.org", "w3.org", "ietf.org", "arstechnica.com",
)

TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "ref", "cmpid", "mc_cid",
                     "mc_eid", "igshid", "spm", "yclid")


def domain_of(url: str) -> str:
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def norm_url(url: str) -> str:
    """Canonical form used for de-duplication.

    Tracking parameters and the fragment are dropped because the same article
    arrives from four engines with four different pairs of them, and the path
    loses its trailing slash for the same reason.
    """
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return ""
    if not parsed.netloc:
        return ""
    pairs = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
             if not k.lower().startswith(TRACKING_PREFIXES)]
    return urllib.parse.urlunparse((
        parsed.scheme or "https",
        parsed.netloc,
        parsed.path.rstrip("/"),
        "",
        urllib.parse.urlencode(pairs),
        "",
    ))


def decode_bing(url: str) -> str:
    """Decode a Bing ``/ck/a`` redirect into its real target.

    The target travels in the ``u`` parameter as ``a1`` followed by unpadded
    URL-safe base64. Anything unexpected is returned untouched rather than
    guessed at.
    """
    if "bing.com/ck/a" not in url:
        return url
    try:
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    except ValueError:
        return url
    value = (params.get("u") or [""])[0]
    if not value.startswith("a1"):
        return url
    payload = value[2:]
    payload += "=" * (-len(payload) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload).decode("utf-8", "ignore")
    except (ValueError, TypeError):
        return url
    return decoded or url


def is_junk(url: str) -> bool:
    host = domain_of(url)
    return not host or any(marker in host for marker in JUNK)


def score(candidate: dict, query: str, news: bool, lang: str = "es") -> float:
    host = domain_of(candidate.get("url", ""))
    if not host or any(marker in host for marker in JUNK):
        return -1.0
    value = 0.0
    if any(trusted in host for trusted in TRUST):
        value += 3.0
    if "wikipedia.org" in host:
        if host.startswith(lang + "."):
            value += 1.0
        elif not host.startswith(("es.", "en.")):
            value -= 0.5
    if host.endswith((".gov", ".edu", ".int")):
        value += 2.0
    elif host.endswith(".org"):
        value += 0.5
    tokens = {word for word in _words(query) if len(word) > 2}
    haystack = (candidate.get("title", "") + " " + candidate.get("body", "")).lower()
    if tokens:
        value += 3.0 * sum(1 for token in tokens if token in haystack) / len(tokens)
    if (candidate.get("kind") == "news" or candidate.get("date")) and news:
        value += 2.0
    value += max(0.0, 1.0 - candidate.get("rank", 5) * 0.1)
    if urllib.parse.urlparse(candidate.get("url", "")).path in ("", "/"):
        value -= 0.5
    return value


def _words(text: str) -> list[str]:
    out = []
    for word in "".join(c if c.isalnum() else " " for c in text.lower()).split():
        out.append(word)
    return out


def rank(candidates: list[dict], query: str, *, news: bool, lang: str = "es",
         limit: int = 10, per_host: int = 2) -> list[dict]:
    """Normalise, deduplicate, cap per host and order by score."""
    seen: set[str] = set()
    per_host_count: dict[str, int] = {}
    ranked: list[tuple[float, dict]] = []
    for candidate in candidates:
        url = norm_url(candidate.get("url", ""))
        if not url.startswith("http"):
            continue
        item = dict(candidate)
        item["url"] = url
        value = score(item, query, news, lang)
        if value < 0:
            continue
        if url in seen:
            continue
        host = domain_of(url)
        if per_host_count.get(host, 0) >= per_host:
            continue
        seen.add(url)
        per_host_count[host] = per_host_count.get(host, 0) + 1
        ranked.append((value, item))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in ranked][:limit]
