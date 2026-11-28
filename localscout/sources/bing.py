"""Bing source: scrapes the public results page.

Bing is the fallback engine. DuckDuckGo answers with an anti-bot page from some
networks, Bing keeps serving HTML, and the markup has been stable for years.
"""

from __future__ import annotations

from ..rank import decode_bing, norm_url
from . import _html, _http
from ._record import record

SEARCH_URL = "https://www.bing.com/search"


def parse_results(markup: str, n: int = 10) -> list[dict]:
    root = _html.parse(markup)
    out = []
    for index, item in enumerate(root.find_all("li", "b_algo")):
        if len(out) >= n:
            break
        heading = item.find("h2")
        anchor = heading.find("a") if heading is not None else None
        if anchor is None:
            continue
        url = norm_url(decode_bing(anchor.attrs.get("href", "")))
        if not url.startswith("http"):
            continue
        caption = item.find("p")
        out.append(record(
            title=anchor.text(),
            url=url,
            body=caption.text() if caption is not None else "",
            kind="web",
            rank=index,
        ))
    return out


def search(query: str, n: int, cfg) -> list[dict]:
    url = SEARCH_URL + "?" + _http.urlencode({"q": query, "count": max(n, 10)})
    try:
        body = _http.fetch(url, timeout=cfg.search.fetch_timeout,
                           max_bytes=cfg.search.max_bytes, accept="text/html")
    except _http.FetchError:
        return []
    return parse_results(_http.decode(body), n)
