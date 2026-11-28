"""Source registry. A source is a module exposing ``search(query, n, cfg)``.

Adding a source means adding one file and one entry in :data:`REGISTRY`.
"""

from __future__ import annotations

from . import bing, ddg, gnews, wikipedia
from ._record import record

REGISTRY = {
    "ddg": ddg,
    "bing": bing,
    "gnews": gnews,
    "wikipedia": wikipedia,
}

NEWS_ONLY = frozenset({"gnews"})

__all__ = ["REGISTRY", "NEWS_ONLY", "enabled", "record"]


def enabled(names: tuple[str, ...]) -> list:
    return [REGISTRY[name] for name in names if name in REGISTRY]


def name_of(module) -> str:
    return module.__name__.rsplit(".", 1)[-1]
