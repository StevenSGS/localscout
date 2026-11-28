"""Google News RSS source.

No API key and no scraping: the RSS search endpoint returns plain XML, which is
the cheapest way to get dated headlines with the publisher name attached.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from . import _html, _http
from ._record import record

RSS_URL = "https://news.google.com/rss/search"

LOCALES = {
    "es": {"hl": "es-419", "gl": "US", "ceid": "US:es-419"},
    "en": {"hl": "en-US", "gl": "US", "ceid": "US:en"},
}


def parse_rss(xml_text: str, n: int = 10) -> list[dict]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out = []
    for index, item in enumerate(root.iter("item")):
        if len(out) >= n:
            break
        title = _html.clean(item.findtext("title", ""))
        link = _html.clean(item.findtext("link", ""))
        if not title or not link:
            continue
        out.append(record(
            title=title,
            url=link,
            date=_html.clean(item.findtext("pubDate", "")),
            source=_html.clean(item.findtext("source", "")),
            kind="news",
            rank=index,
        ))
    return out


def search(query: str, n: int, cfg) -> list[dict]:
    lang = cfg.search.lang if cfg.search.lang in LOCALES else "en"
    params = {"q": query, **LOCALES[lang]}
    url = RSS_URL + "?" + _http.urlencode(params)
    try:
        body = _http.fetch(url, timeout=cfg.search.fetch_timeout,
                           max_bytes=cfg.search.max_bytes,
                           accept="application/rss+xml, application/xml")
    except _http.FetchError:
        return []
    return parse_rss(_http.decode(body), n)
