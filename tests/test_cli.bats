#!/usr/bin/env bats
# CLI contract. No model backend is used: these cover argument handling, the
# extractive mode and the shape of the JSON a script consumes. The one test that
# reaches a live source accepts both a result and a block, so the suite is
# deterministic on a network-isolated runner.

setup() {
  ROOT="$BATS_TEST_DIRNAME/.."
  export SANDBOX="$BATS_TEST_TMPDIR"
  mkdir -p "$SANDBOX"
  export LOCALSCOUT_SEARCH_FETCH_TIMEOUT=5
  LS="$ROOT/bin/localscout"
  python3 "$LS" --version >/dev/null 2>&1 || skip "python3 not usable"
}

json_check() {
  printf '%s' "$1" | python3 -c '
import json, sys
payload = json.load(sys.stdin)
for key in ("query", "answer", "mode", "plan", "sources", "usage", "timings"):
    assert key in payload, key
assert isinstance(payload["sources"], list)
'
}

@test "version is printed" {
  run "$LS" --version
  [ "$status" -eq 0 ]
  [[ "$output" =~ ^localscout\ [0-9]+\.[0-9]+\.[0-9]+$ ]]
}

@test "help lists the contract flags" {
  run "$LS" --help
  [ "$status" -eq 0 ]
  for flag in --json --fast --no-llm --verbose --source --version; do
    [[ "$output" == *"$flag"* ]]
  done
}

@test "no arguments is a usage error" {
  run "$LS"
  [ "$status" -eq 2 ]
}

@test "an unknown flag is a usage error" {
  run "$LS" --frobnicate question
  [ "$status" -eq 2 ]
}

@test "an unknown source name is a configuration error" {
  run "$LS" --no-llm --source altavista question
  [ "$status" -eq 2 ]
  [[ "$output" == *altavista* ]]
}

@test "a broken configuration file is a configuration error" {
  printf '[search]\nmax_sources =\n' >"$SANDBOX/broken.toml"
  run "$LS" --no-llm -c "$SANDBOX/broken.toml" question
  [ "$status" -eq 2 ]
}

@test "an empty query is rejected" {
  run "$LS" --no-llm "   "
  [ "$status" -eq 2 ]
}

@test "no sources enabled exits three with a JSON error" {
  printf '[sources]\nenabled = []\n' >"$SANDBOX/empty.toml"
  run "$LS" --no-llm --json -c "$SANDBOX/empty.toml" question
  [ "$status" -eq 3 ]
  [[ "$output" == *'"error"'* ]]
}

@test "no-llm runs without a backend and stays extractive" {
  run "$LS" --no-llm --json --source wikipedia unittest
  if [ "$status" -eq 0 ]; then
    [[ "$output" == *'"mode": "extractive"'* ]]
    json_check "$output"
  else
    [ "$status" -eq 3 ]
  fi
}

@test "verbose progress stays off stdout" {
  run sh -c '"$1" --no-llm --json -v --source wikipedia unittest 2>"$2/stderr.txt"' \
    _ "$LS" "$SANDBOX"
  if [ "$status" -eq 0 ]; then
    json_check "$output"
    [ -s "$SANDBOX/stderr.txt" ]
  else
    [ "$status" -eq 3 ]
  fi
}

@test "the environment overrides the configuration" {
  LOCALSCOUT_SEARCH_LANG=es run "$LS" --no-llm --json --source bing unittest
  if [ "$status" -eq 0 ]; then
    [[ "$output" == *'"lang": "es"'* ]]
  else
    [ "$status" -eq 3 ]
  fi
}

@test "json mode reports errors as json" {
  run "$LS" --no-llm --json --source nope "x"
  [ "$status" -eq 2 ]
  echo "$output" | python3 -m json.tool >/dev/null
  [[ "$output" == *'"error"'* ]]
}

@test "plain mode keeps errors human readable" {
  run "$LS" --no-llm --source nope "x"
  [ "$status" -eq 2 ]
  [[ "$output" == *"unknown source"* ]]
  [[ "$output" != *'"error"'* ]]
}
