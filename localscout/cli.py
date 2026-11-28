"""Command line entry point.

Exit codes are part of the contract, documented in both READMEs:

  0  success
  1  runtime failure
  2  usage or configuration error
  3  no usable search results
  4  the model was required and failed
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from . import __version__, extract, plan as planner, rank, synthesize
from .config import Config, ConfigError
from .config import load as load_config
from .llm import Llm

PROGRAM = "localscout"
FAST_SOURCES = 2
FAST_SCAN = 8
FAST_CHARS = 1500
FAST_TIMEOUT = 8.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="Local-first web search with cited sources.",
        epilog="Exit codes: 0 ok, 1 runtime failure, 2 usage or config error, "
               "3 no results, 4 model failure.",
    )
    parser.add_argument("query", nargs="+", help="question or topic")
    parser.add_argument("-c", "--config", metavar="FILE", help="configuration file")
    parser.add_argument("-m", "--model", help="model id for the local endpoint")
    parser.add_argument("--api-base", help="OpenAI-compatible base URL")
    parser.add_argument("-n", "--sources", type=int, help="pages to visit")
    parser.add_argument("--max-chars", type=int, help="characters kept per source")
    parser.add_argument("--lang", choices=("auto", "es", "en"), help="source language")
    parser.add_argument("--source", action="append", metavar="NAME",
                        help="use only this source (repeatable): ddg, bing, gnews, wikipedia")
    parser.add_argument("--news", action="store_true", help="force the news plan")
    parser.add_argument("--fast", action="store_true",
                        help="fewer sources, no planner, shorter answer")
    parser.add_argument("--no-llm", action="store_true",
                        help="extractive mode: no model, results only")
    parser.add_argument("--json", action="store_true", help="machine readable output")
    parser.add_argument("-v", "--verbose", action="store_true", help="progress on stderr")
    parser.add_argument("--version", action="version",
                        version=f"{PROGRAM} {__version__}")
    return parser


def _log(verbose: bool, message: str) -> None:
    if verbose:
        print(f"  · {message}", file=sys.stderr)


def _fail(message: str, as_json: bool = False) -> None:
    # A caller that asked for JSON must be able to parse failures too; anything
    # else forces it to special-case the error path with a text scraper.
    if as_json:
        print(json.dumps({"error": message}), file=sys.stderr)
    else:
        print(f"{PROGRAM}: {message}", file=sys.stderr)


def _apply_flags(config: Config, args) -> Config:
    overrides = {}
    if args.model:
        overrides["llm__model"] = args.model
    if args.api_base:
        overrides["llm__api_base"] = args.api_base
    if args.lang:
        overrides["search__lang"] = args.lang
    if args.max_chars:
        overrides["search__max_chars"] = max(500, args.max_chars)
    if args.sources:
        overrides["search__max_sources"] = max(1, args.sources)
    if args.source:
        overrides["sources__enabled"] = args.source
    config = config.with_overrides(**overrides)
    if args.fast:
        config = config.with_overrides(
            search__max_sources=min(config.search.max_sources, FAST_SOURCES),
            search__scan=min(config.search.scan, FAST_SCAN),
            search__max_chars=min(config.search.max_chars, FAST_CHARS),
            search__fetch_timeout=min(config.search.fetch_timeout, FAST_TIMEOUT),
        )
    return config


def run(args) -> int:
    try:
        config = _apply_flags(load_config(args.config), args)
    except ConfigError as exc:
        _fail(str(exc), args.json)
        return 2

    query = " ".join(args.query).strip()
    if not query:
        _fail("empty query", args.json)
        return 2

    started = time.monotonic()
    timings: dict[str, float] = {}
    llm = Llm(config.llm, verbose=lambda msg: _log(args.verbose, msg))
    use_llm = not args.no_llm

    if use_llm and not llm.available():
        _log(args.verbose, f"no model at {config.llm.api_base}; extractive mode")
        use_llm = False

    if use_llm:
        mark = time.monotonic()
        plan = planner.plan_query(llm, query, args.news or None)
        timings["plan"] = round(time.monotonic() - mark, 2)
    else:
        plan = planner.fallback_plan(query, args.news or None)
    _log(args.verbose, f"plan: {json.dumps(plan, ensure_ascii=False)}")
    if config.search.lang in ("es", "en"):
        plan["lang"] = config.search.lang

    mark = time.monotonic()
    candidates = planner.gather(plan, config,
                                verbose=lambda msg: _log(args.verbose, msg))
    timings["search"] = round(time.monotonic() - mark, 2)
    if not candidates:
        if args.json:
            print(json.dumps({"query": query, "error": "no results"},
                             ensure_ascii=False))
        else:
            _fail("no usable search results")
        return 3

    mark = time.monotonic()
    if use_llm:
        chosen = synthesize.select(llm, candidates, query, config.search.max_sources)
    else:
        chosen = candidates[: config.search.max_sources]
    timings["select"] = round(time.monotonic() - mark, 2)
    _log(args.verbose, "visiting: " + ", ".join(rank.domain_of(c["url"]) for c in chosen))

    mark = time.monotonic()
    sources = synthesize.fetch(chosen, config,
                               verbose=lambda msg: _log(args.verbose, msg))
    timings["fetch"] = round(time.monotonic() - mark, 2)

    answer_mode = "extractive"
    answer = ""
    if use_llm:
        mark = time.monotonic()
        try:
            answer = synthesize.synthesize(llm, query, sources)
            answer = synthesize.prune_citations(answer, sources)
            if answer.strip():
                answer_mode = "model"
        except Exception as exc:
            _log(args.verbose, f"synthesis failed: {exc}; falling back")
            answer = ""
        timings["synthesize"] = round(time.monotonic() - mark, 2)
    if not answer:
        answer = synthesize.extractive(query, sources)

    total = round(time.monotonic() - started, 1)
    prompt_tokens, completion_tokens = llm.total_tokens() if use_llm else (0, 0)

    if args.json:
        cited = set(synthesize.cited_indices(answer, len(sources)))
        print(json.dumps({
            "query": query,
            "answer": answer,
            "mode": answer_mode,
            "plan": plan,
            "sources": [
                {"title": item["title"], "url": item["url"],
                 "date": item.get("date", ""), "domain": rank.domain_of(item["url"]),
                 "cited": index in cited}
                for index, item in enumerate(sources, 1)
            ],
            "usage": {"prompt_tokens": prompt_tokens,
                      "completion_tokens": completion_tokens},
            "timings": timings,
            "total_seconds": total,
        }, ensure_ascii=False, indent=2))
    else:
        _render(query, answer, sources, answer_mode, total, config, args)

    _log(args.verbose, f"timings {json.dumps(timings)} total={total}s")
    return 0


def _render(query: str, answer: str, sources: list[dict], mode: str, total: float,
            config: Config, args) -> None:
    print(answer)
    print()
    print("Sources:")
    for index, item in enumerate(sources, 1):
        extra = item.get("source") or rank.domain_of(item["url"])
        if item.get("date"):
            extra = f"{extra} · {item['date']}"
        print(f"{index}. {item['title']}")
        print(f"   {item['url']}")
        print(f"   {extra}")
    if args.verbose:
        model = config.llm.model if mode == "model" else "no model"
        print(f"\n{mode} · {model} · {len(sources)} sources · {total}s", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.verbose and not extract.have_trafilatura():
        _log(True, "trafilatura not installed; plain text extraction")
    try:
        return run(args)
    except KeyboardInterrupt:
        print(f"\n{PROGRAM}: cancelled", file=sys.stderr)
        return 130
    except Exception as exc:
        _fail(f"unexpected failure: {exc}", getattr(args, "json", False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
