"""Article body extraction, with trafilatura when available.

The fallback is not a stub: pages without trafilatura still yield readable text
from ``article``, ``main`` or ``body`` with navigation and scripts removed. That
keeps the extractive mode useful on a bare standard library install.
"""

from __future__ import annotations

from .sources import _html, _http

DROP = {"script", "style", "nav", "footer", "header", "aside", "form",
        "noscript", "svg", "iframe"}
MIN_USEFUL = 200

try:
    import trafilatura
except ImportError:
    trafilatura = None


def have_trafilatura() -> bool:
    return trafilatura is not None


def extract(markup: str, url: str = "") -> str:
    """Return clean article text, or an empty string when nothing is usable."""
    if trafilatura is not None:
        try:
            text = trafilatura.extract(markup, url=url, output_format="txt",
                                       include_comments=False, include_tables=True,
                                       favor_precision=True, deduplicate=True)
        except Exception:
            text = None
        if text and len(text.strip()) > MIN_USEFUL:
            return _html.clean(text)
    return _html.clean(_plain_text(markup))


def _plain_text(markup: str) -> str:
    root = _html.parse(markup)
    for node in list(root.iter()):
        if node.tag in DROP:
            _detach(node)
    container = (_find_first_tag(root, "article") or _find_first_tag(root, "main")
                 or _find_first_tag(root, "body"))
    return container.text() if container is not None else root.text()


def _find_first_tag(root, tag: str):
    return root.find(tag)


def _detach(node) -> None:
    parent = node.parent
    if parent is None:
        return
    parent.children = [child for child in parent.children if child is not node]


def fetch_text(url: str, *, timeout: float, max_bytes: int) -> str:
    """Download a page and extract its body. Empty string on any failure."""
    try:
        body = _http.fetch(url, timeout=timeout, max_bytes=max_bytes,
                           accept="text/html,application/xhtml+xml,text/plain")
    except _http.FetchError:
        return ""
    return extract(_http.decode(body), url)


def clip(text: str, limit: int) -> str:
    """Cut at a sentence boundary when one is close enough to the limit."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "), cut.rfind(".\n"))
    if boundary > int(limit * 0.6):
        cut = cut[: boundary + 1]
    return cut.rstrip() + " [...]"
