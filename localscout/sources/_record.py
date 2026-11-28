"""The record shape every source returns.

Kept out of the package ``__init__`` so source modules can import it without a
circular import through the registry.
"""

from __future__ import annotations


def record(*, title: str, url: str, body: str = "", date: str = "",
           source: str = "", kind: str = "web", rank: int = 0) -> dict:
    return {
        "title": title,
        "url": url,
        "body": body,
        "date": date,
        "source": source,
        "kind": kind,
        "rank": rank,
    }
