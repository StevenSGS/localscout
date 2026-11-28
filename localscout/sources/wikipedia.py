"""Wikipedia source: MediaWiki search plus the intro extract of each hit.

The extract arrives with the search call in the same request cycle, so a
definition can be answered by this source alone.
"""

from __future__ import annotations

import json
import urllib.parse

from . import _html, _http
from ._record import record

API = "https://{lang}.wikipedia.org/w/api.php"
LANG_PREFIXES = {"es": "es", "en": "en"}
MAX_HITS = 2


def parse_search(payload: str) -> list[dict]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return []
    hits = ((data.get("query") or {}).get("search")) or []
    out = []
    for hit in hits[:MAX_HITS]:
        title = str(hit.get("title") or "").strip()
        if not title:
            continue
        snippet = _html.clean(_strip_tags(str(hit.get("snippet") or "")))
        out.append({"title": title, "snippet": snippet})
    return out


def parse_extract(payload: str) -> str:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return ""
    pages = (data.get("query") or {}).get("pages") or {}
    for page in pages.values():
        text = _html.clean(str(page.get("extract") or ""))
        if text:
            return text
    return ""


def _strip_tags(markup: str) -> str:
    return _html.parse(markup).text()


def page_url(lang: str, title: str) -> str:
    return f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))


def search(query: str, n: int, cfg) -> list[dict]:
    lang = LANG_PREFIXES.get(cfg.search.lang, "en")
    found = _query(lang, cfg, {
        "action": "query", "list": "search", "srsearch": query,
        "srlimit": str(min(MAX_HITS, max(1, n))), "format": "json",
    })
    out = []
    for index, hit in enumerate(parse_search(found)):
        body = parse_extract(_query(lang, cfg, {
            "action": "query", "prop": "extracts", "exintro": "1",
            "explaintext": "1", "titles": hit["title"], "format": "json",
            "redirects": "1",
        })) or hit["snippet"]
        if not body:
            continue
        out.append(record(
            title=f"{hit['title']} - Wikipedia",
            url=page_url(lang, hit["title"]),
            body=body,
            source="Wikipedia",
            kind="wiki",
            rank=index,
        ))
    return out


def _query(lang: str, cfg, params: dict) -> str:
    url = API.format(lang=lang) + "?" + _http.urlencode(params)
    try:
        body = _http.fetch(url, timeout=cfg.search.fetch_timeout,
                           max_bytes=min(cfg.search.max_bytes, 200_000),
                           accept="application/json",
                           agent=_http.WIKI_USER_AGENT)
    except _http.FetchError:
        return ""
    return _http.decode(body)
