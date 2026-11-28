# localscout

[![CI](https://github.com/StevenSGS/localscout/actions/workflows/ci.yml/badge.svg)](https://github.com/StevenSGS/localscout/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

[Español](README.md) · **English**

Web search with a local model and citations that can be checked.

`localscout` plans the query, runs the engines in parallel, scores and normalises
the results, visits only the chosen sources and answers citing nothing but what
was read. With no model available it still returns the results it found, without
synthesis.

```console
$ localscout --no-llm --source wikipedia -n 2 "write ahead logging"
## write ahead logging

1. **Write-ahead logging - Wikipedia**
   In computer science, write-ahead logging (WAL) is a family of techniques for providing atomicity and durability (two of the ACID properties) in database systems.[1] A write ahead log is an append-only auxiliary disk-resident structure used for crash and transaction recovery. [...]
   https://en.wikipedia.org/wiki/Write-ahead_logging

2. **Algorithms for Recovery and Isolation Exploiting Semantics - Wikipedia**
   In computer science, Algorithms for Recovery and Isolation Exploiting Semantics, or ARIES, is a recovery algorithm designed to work with a no-force, steal database approach; it is used by IBM Db2, Microsoft SQL Server and many other database systems.[1] IBM Fellow Chandrasekaran Mohan is the primary inventor of the ARIES family of algorithms.[2] Three main principles lie behind ARIES: - Write-ahea [...]
   https://en.wikipedia.org/wiki/Algorithms_for_Recovery_and_Isolation_Exploiting_Semantics

Sources:
1. Write-ahead logging - Wikipedia
   https://en.wikipedia.org/wiki/Write-ahead_logging
   Wikipedia
2. Algorithms for Recovery and Isolation Exploiting Semantics - Wikipedia
   https://en.wikipedia.org/wiki/Algorithms_for_Recovery_and_Isolation_Exploiting_Semantics
   Wikipedia
```

![Extractive search with real sources](docs/screenshots/01-search.png)

## Why it exists

A search engine returns links. An answer with citations returns claims tied to a
specific document, and that difference matters when the prose comes from a small
model that hallucinates easily.

| Stage | What happens | Needs the model |
|---|---|---|
| `plan` | The question becomes one to three short queries | Yes |
| `gather` | ddgs, Bing, Google News RSS and Wikipedia in parallel | No |
| `rank` | Scoring by domain, term overlap and position | No |
| `select` | Choice of the sources to visit | Yes |
| `fetch` | Download and extraction of the article body | No |
| `synthesize` | Answer with `[n]` marks over the sources read | Yes |

The three stages that do not need the model always run. When the endpoint is
down, the planner derives a plan from the question, the ranking picks the
sources, and the output arrives as a list — the mode the JSON reports as
`extractive`.

The citation guarantee is applied after generation: any `[n]` pointing outside
the downloaded set is removed, and the cut is reflected in the `cited` field of
the JSON. A model writing `[9]` with three sources cannot produce a false
citation.

## Installation

Requires Python 3.11 or newer.

```sh
git clone https://github.com/StevenSGS/localscout.git
cd localscout
./install.sh
```

Installs to `~/.local/bin/localscout` and `~/.local/lib/localscout/`. Supports
`--prefix` and `--uninstall`.

Optional dependencies, declared as extras:

```sh
pip install localscout          # standard library only, extractive mode
pip install "localscout[full]"  # trafilatura + ddgs + rich
```

| Extra | What it adds | Without it |
|---|---|---|
| `trafilatura` | Article body extraction | Plain text from `article`, `main` or `body` |
| `ddgs` | Primary DuckDuckGo engine | The lite endpoint is scraped |
| `rich` | Unused for now; reserved for rendering | Plain text output |

## Usage

```sh
localscout "who won the 2022 world cup"
localscout --fast "bitcoin price today"
localscout --no-llm -n 2 "write ahead logging"
localscout --json "fusion power status" | jq .answer
localscout --source bing --source wikipedia -v "linux kernel 6.12"
```

| Flag | Effect |
|---|---|
| `--no-llm` | Forces extractive mode. The endpoint is never touched |
| `--fast` | At most two sources, no planner, shorter answer |
| `--json` | Machine readable output with plan, sources, usage and timings |
| `--source NAME` | Restricts the engines, repeatable: `ddg`, `bing`, `gnews`, `wikipedia` |
| `-n N` | Pages to visit |
| `--lang` | `auto`, `es` or `en` |
| `-v` | Progress on stderr. Stdout stays clean |
| `-c FILE` | Alternative configuration file |

Exit codes: `0` success, `1` runtime failure, `2` usage or configuration error,
`3` no results, `4` model failure when it was required.

## Configuration

In `~/.config/localscout/config.toml`. The file is optional: every key has a
working default. `config/example.toml` documents the full set.

| Section | Key | Effect |
|---|---|---|
| `llm` | `api_base` | OpenAI-compatible base, `http://127.0.0.1:8080/v1` by default |
| `llm` | `model`, `api_key`, `timeout` | Identifier, credential and wait ceiling |
| `search` | `max_sources`, `scan` | Pages visited and results requested per engine |
| `search` | `max_chars`, `max_bytes`, `fetch_timeout` | Per-page clip and per-download limits |
| `search` | `lang`, `region`, `per_host`, `workers` | Language, region, per-domain cap and concurrency |
| `sources` | `enabled` | Active engines and their order |

Every key can be overridden from the environment with the pattern
`LOCALSCOUT_<SECTION>_<KEY>`, and from a command line flag, which wins over
everything else:

```sh
LOCALSCOUT_LLM_API_BASE=http://127.0.0.1:11434/v1 \
LOCALSCOUT_LLM_MODEL=my-model \
localscout "query"
```

Any OpenAI-compatible endpoint works: llama.cpp, vLLM, Ollama or LM Studio. No
model name is bundled.

## Adding a source

Each module under `localscout/sources/` exposes
`search(query, n, cfg) -> list[dict]`. The registry lives in
`sources/__init__.py`.

```python
from . import _http
from ._record import record


def search(query: str, n: int, cfg) -> list[dict]:
    url = "https://example.org/search?" + _http.urlencode({"q": query})
    try:
        body = _http.fetch(url, timeout=cfg.search.fetch_timeout,
                           max_bytes=cfg.search.max_bytes)
    except _http.FetchError:
        return []
    return [record(title="...", url="...", body="...", kind="web", rank=0)]
```

All network access goes through `_http.fetch`, so timeouts and the byte cap are
applied in one place. A new module needs one line in `REGISTRY` to join the
pipeline.

## Tests

```sh
python3 -m unittest discover -s tests -t tests -v
bats tests/test_cli.bats
```

The parsers are tested against real responses stored in `tests/fixtures/`: a Bing
results page, a DuckDuckGo lite page, a Google News RSS feed, the Wikipedia search
response and its extract, and a full article for extraction. The suite opens no
socket.

The model is replaced by a double returning fixed replies, so the pipeline
invariants are checked without a GPU: citations never leave the read set, an
invented index is discarded, and an empty or garbage reply ends in extractive
mode.

![131 unit tests and 13 CLI tests](docs/screenshots/02-tests.png)

## Compatibility

| Platform | Status | Note |
|---|---|---|
| Linux | Yes | Debian and Alpine covered in CI |
| macOS | Yes | Not covered in CI |
| FreeBSD | Yes | Not covered in CI |
| Windows | No | Through WSL only |
| Termux | Yes | `trafilatura` needs lxml to compile |

## Limitations

- Scraping Bing and the DuckDuckGo lite endpoint breaks when the markup changes
  or the block gets stricter. The fixtures detect the break, they do not prevent
  it.
- Without `ddgs` installed, DuckDuckGo often answers with an anti-bot page and
  that source returns zero results. Bing keeps working.
- Google News only joins when the plan marks the query as news.
- Synthesis needs a model with enough context for the clipped sources. A small
  model tends to ignore `[n]`; the answer is then trimmed, not corrected.

## License

MIT — see [LICENSE](LICENSE).
