"""Source selection and synthesis.

Two invariants hold here and are what the tests pin down:

* The model only ever sees the indexed list of candidates, so an index it
  invents is discarded instead of resolved to something else.
* Synthesis is given exactly the sources that were fetched, and the cited set is
  filtered afterwards against those sources. Whatever the model writes, no
  citation can point outside what was read.
"""

from __future__ import annotations

import concurrent.futures
import re

from . import extract, rank
from .llm import Llm, parse_json_object

SELECT_SCHEMA = {
    "type": "object",
    "properties": {"selected": {"type": "array", "items": {"type": "integer"}}},
    "required": ["selected"],
    "additionalProperties": False,
}

SELECT_SYSTEM = (
    "A source evaluator. From the numbered results, pick the ones most useful "
    "and reliable for the question. Prefer primary sources, official bodies, "
    "reputed outlets and documentation; avoid duplicates from the same site, "
    "aggregators, forums and thin content. Only return indices that appear in "
    "the list. Reply with the JSON object of the schema."
)

SYNTH_SYSTEM = (
    "A research assistant answering from numbered web sources.\n"
    "Rules:\n"
    "- Use only the numbered sources. Never add outside facts.\n"
    "- Mark every claim with the source number in brackets, such as [1] or [3].\n"
    "- If the sources do not answer the question, say what is missing.\n"
    "- Ignore promotional or speculative passages.\n"
    "- Prefer verifiable detail: figures, dates, names, results.\n"
    "- Structure the answer in Markdown with short paragraphs and lists.\n"
    "- Do not add a sources section; the tool prints it.\n"
    "Answer in the language of the question."
)

CITATION = re.compile(r"\[(\d+)\]")


def select(llm: Llm, candidates: list[dict], query: str, k: int) -> list[dict]:
    """Ask the model which candidates to visit, falling back to the ranking."""
    if len(candidates) <= k:
        return candidates[:k]
    lines = []
    for index, candidate in enumerate(candidates):
        snippet = (candidate.get("body") or "")[:180]
        date = f" ({candidate['date']})" if candidate.get("date") else ""
        lines.append(f"[{index}] {rank.domain_of(candidate['url'])} - "
                     f"{candidate['title'][:100]}{date} - {snippet}")
    try:
        raw = llm.chat(
            [{"role": "system", "content": SELECT_SYSTEM},
             {"role": "user", "content": f"Question: {query}\n\nResults:\n"
              + "\n".join(lines)}],
            max_tokens=120, temperature=0.0, schema=SELECT_SCHEMA,
        )
    except Exception:
        return candidates[:k]
    chosen = []
    for value in parse_json_object(raw).get("selected") or []:
        try:
            index = int(value)
        except (TypeError, ValueError):
            continue
        if 0 <= index < len(candidates) and index not in chosen:
            chosen.append(index)
    if not chosen:
        return candidates[:k]
    return [candidates[index] for index in chosen[:k]]


def fetch(sources: list[dict], cfg, *, verbose=None) -> list[dict]:
    """Download the body of each source; keep the snippet when that fails."""
    log = verbose or (lambda _msg: None)

    def work(item: dict) -> dict:
        text = extract.fetch_text(item["url"], timeout=cfg.search.fetch_timeout,
                                  max_bytes=cfg.search.max_bytes)
        updated = dict(item)
        if text:
            updated["content"] = extract.clip(text, cfg.search.max_chars)
            log(f"read {rank.domain_of(item['url'])} ({len(updated['content'])} chars)")
        else:
            updated["content"] = extract.clip(item.get("body") or "",
                                             min(cfg.search.max_chars, 600))
            log(f"snippet only: {rank.domain_of(item['url'])}")
        return updated

    with concurrent.futures.ThreadPoolExecutor(max_workers=cfg.search.workers) as pool:
        return list(pool.map(work, sources))


def build_prompt(query: str, sources: list[dict]) -> list[dict]:
    blocks = []
    for index, item in enumerate(sources, 1):
        date = f" | date: {item['date']}" if item.get("date") else ""
        blocks.append(f"[{index}] {item['title']}\nURL: {item['url']}{date}\n"
                      f"{item.get('content', '')}")
    return [
        {"role": "system", "content": SYNTH_SYSTEM},
        {"role": "user", "content": f"Question: {query}\n\nSources:\n\n"
                                    + "\n\n".join(blocks)},
    ]


def synthesize(llm: Llm, query: str, sources: list[dict], *, max_tokens: int | None = None) -> str:
    return llm.chat(build_prompt(query, sources), max_tokens=max_tokens, temperature=0.2)


def cited_indices(answer: str, limit: int) -> list[int]:
    """Citation numbers present in the text, clamped to the real source count."""
    seen = []
    for match in CITATION.finditer(answer or ""):
        index = int(match.group(1))
        if 1 <= index <= limit and index not in seen:
            seen.append(index)
    return seen


def prune_citations(answer: str, sources: list[dict]) -> str:
    """Drop citations that point at a source that was never fetched.

    Removing a citation leaves doubled spaces and a space before punctuation,
    which is tidied here so the answer reads as if it had never been there.
    """
    limit = len(sources)

    def replace(match: re.Match) -> str:
        index = int(match.group(1))
        return match.group(0) if 1 <= index <= limit else ""

    text = CITATION.sub(replace, answer or "")
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return text.rstrip()


def extractive(query: str, sources: list[dict]) -> str:
    """Answer without a model: the ranked list itself, with its snippets."""
    lines = [f"## {query}", ""]
    for index, item in enumerate(sources, 1):
        date = f" · {item['date']}" if item.get("date") else ""
        lines.append(f"{index}. **{item['title']}**{date}")
        snippet = (item.get("content") or item.get("body") or "").strip()
        if snippet:
            lines.append(f"   {extract.clip(snippet, 400)}")
        lines.append(f"   {item['url']}")
        lines.append("")
    return "\n".join(lines).rstrip()
