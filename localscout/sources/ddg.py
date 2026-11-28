"""DuckDuckGo source.

Uses the ``ddgs`` package when installed, because it copes with the endpoint's
rotation and rate limits better than any hand-rolled scraper. Without it the
lite HTML endpoint is parsed directly, which keeps the source working in a
plain standard library install.
"""

from __future__ import annotations

import urllib.parse

from . import _http, _html
from ._record import record

LITE_URL = "https://lite.duckduckgo.com/lite/"

try:
    from ddgs import DDGS
except ImportError:
    DDGS = None


def parse_lite(markup: str, n: int = 10) -> list[dict]:
    """Extract results from a DuckDuckGo lite results page.

    The lite layout puts the anchor in ``a.result-link`` and the snippet in the
    ``td.result-snippet`` of the following rows, with no wrapping container per
    result, so rows are walked in document order instead of by parent.
    """
    root = _html.parse(markup)
    links = list(root.find_all("a", "result-link"))
    out = []
    for index, link in enumerate(links[:n]):
        title = link.text()
        href = link.attrs.get("href", "")
        if not href:
            continue
        out.append(record(title=title, url=_unwrap(href), body=_snippet(link),
                          kind="web", rank=index))
    return out


def _unwrap(href: str) -> str:
    """DuckDuckGo lite sometimes wraps the target in a redirect."""
    if "duckduckgo.com/l/" in href:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        target = (query.get("uddg") or [""])[0]
        if target:
            return target
    if href.startswith("//"):
        return "https:" + href
    return href


def _snippet(link) -> str:
    row = link.parent
    while row is not None and row.tag != "tr":
        row = row.parent
    if row is None or row.parent is None:
        return ""
    siblings = list(row.parent.children)
    try:
        position = siblings.index(row)
    except ValueError:
        return ""
    for sibling in siblings[position + 1:position + 4]:
        if not isinstance(sibling, _html.Node):
            continue
        cell = sibling.find(None, "result-snippet")
        if cell is not None:
            return cell.text()
    return ""


def search(query: str, n: int, cfg) -> list[dict]:
    if DDGS is not None:
        found = _via_package(query, n, cfg)
        if found:
            return found
    return _via_lite(query, n, cfg)


def _via_package(query: str, n: int, cfg) -> list[dict]:
    region = cfg.search.region
    if region in ("", "auto"):
        region = "wt-wt"
    try:
        with DDGS(timeout=int(cfg.search.fetch_timeout)) as client:
            items = list(client.text(query, max_results=n, region=region,
                                     safesearch="moderate"))
    except Exception:
        return []
    out = []
    for index, item in enumerate(items[:n]):
        out.append(record(
            title=_html.clean(item.get("title", "")),
            url=item.get("href") or item.get("url") or "",
            body=_html.clean(item.get("body", "")),
            date=item.get("date") or "",
            kind="web",
            rank=index,
        ))
    return out


def _via_lite(query: str, n: int, cfg) -> list[dict]:
    try:
        body = _http.fetch(LITE_URL, timeout=cfg.search.fetch_timeout,
                           max_bytes=cfg.search.max_bytes,
                           data=_http.form({"q": query, "kl": "wt-wt"}),
                           accept="text/html")
    except _http.FetchError:
        return []
    return parse_lite(_http.decode(body), n)
