"""Query planning and candidate gathering.

The planner asks the model for one to three short queries. When the model is
absent or answers nonsense, :func:`fallback_plan` produces an equivalent plan
from the raw question, so nothing downstream can tell the difference.
"""

from __future__ import annotations

import concurrent.futures
import re

from . import rank, sources
from .llm import Llm, parse_json_object

NEWS_WORDS = re.compile(
    r"\b(noticias?|hoy|ayer|ultim[oa]s?|actualidad|reciente|esta semana|"
    r"este mes|breaking|news|live|elecciones|guerra|partido|resultado)\b",
    re.I,
)
SPANISH_HINTS = re.compile(r"[ñáéíóúü¿¡]", re.I)
MAX_QUERIES = 3

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string"},
        "lang": {"type": "string", "enum": ["es", "en"]},
        "queries": {"type": "array", "items": {"type": "string"}},
        "news": {"type": "boolean"},
        "answer_type": {"type": "string",
                        "enum": ["news", "definition", "comparison", "howto",
                                 "list", "opinion", "factual", "other"]},
    },
    "required": ["intent", "lang", "queries", "news", "answer_type"],
    "additionalProperties": False,
}

PLAN_SYSTEM = (
    "A search planner. Turn the question into one to three short keyword queries "
    "(two to six words each) for a web engine.\n"
    "Rules:\n"
    "- Use the language most likely to hold good sources.\n"
    "- news=true only for current events or anything recent.\n"
    "- Never answer the question, only plan the search.\n"
    "Reply with the JSON object of the schema and nothing else."
)


def looks_newsy(query: str) -> bool:
    return bool(NEWS_WORDS.search(query))


def detect_lang(query: str, default: str = "en") -> str:
    return "es" if SPANISH_HINTS.search(query) else default


def fallback_plan(query: str, news: bool | None = None) -> dict:
    wanted = looks_newsy(query) if news is None else news
    return {
        "intent": query,
        "lang": detect_lang(query),
        "queries": [query],
        "news": wanted,
        "answer_type": "news" if wanted else "other",
    }


def normalise(plan: dict, query: str, news: bool | None = None) -> dict:
    """Force a model plan into the shape the rest of the pipeline expects."""
    if not isinstance(plan, dict):
        plan = {}
    queries = [str(item).strip() for item in (plan.get("queries") or [])
               if isinstance(item, str) and str(item).strip()]
    lang = plan.get("lang") if plan.get("lang") in ("es", "en") else detect_lang(query)
    wanted = bool(plan.get("news")) if news is None else (news or bool(plan.get("news")))
    if wanted is None:
        wanted = looks_newsy(query)
    answer_type = plan.get("answer_type")
    if answer_type not in PLAN_SCHEMA["properties"]["answer_type"]["enum"]:
        answer_type = "news" if wanted else "other"
    return {
        "intent": str(plan.get("intent") or query),
        "lang": lang,
        "queries": queries[:MAX_QUERIES] or [query],
        "news": wanted,
        "answer_type": answer_type,
    }


def plan_query(llm: Llm, query: str, news: bool | None = None) -> dict:
    try:
        raw = llm.chat(
            [{"role": "system", "content": PLAN_SYSTEM},
             {"role": "user", "content": query}],
            max_tokens=220, temperature=0.1, schema=PLAN_SCHEMA,
        )
    except Exception:
        return fallback_plan(query, news)
    return normalise(parse_json_object(raw), query, news)


def gather(plan: dict, cfg, *, verbose=None) -> list[dict]:
    """Run every enabled source for every planned query, then rank."""
    log = verbose or (lambda _msg: None)
    modules = sources.enabled(cfg.sources.enabled)
    queries = plan["queries"]
    news = bool(plan["news"])
    collected: list[dict] = []
    for query in queries:
        collected.extend(_run(modules, query, cfg, news, log))
    ranked = rank.rank(collected, queries[0], news=news, lang=plan["lang"],
                       limit=max(cfg.search.scan, cfg.search.max_sources + 2),
                       per_host=cfg.search.per_host)
    log(f"{len(collected)} candidates, {len(ranked)} after ranking")
    return ranked


def _run(modules, query: str, cfg, news: bool, log) -> list[dict]:
    found: list[dict] = []
    wanted = list(modules)
    if not news:
        wanted = [module for module in modules if sources.name_of(module) not in sources.NEWS_ONLY]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(wanted))) as pool:
        futures = {pool.submit(module.search, query, cfg.search.scan, cfg): module
                   for module in wanted}
        for future in concurrent.futures.as_completed(futures):
            module = futures[future]
            name = sources.name_of(module)
            try:
                items = future.result()
            except Exception as exc:
                log(f"{name}: {exc}")
                continue
            log(f"{name}: {len(items)} results for {query!r}")
            found.extend(items)
    return found
