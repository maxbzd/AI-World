#!/usr/bin/env bash
set -euo pipefail
: "${1:?repository with two pinned Git objects required}" "${2:?new disposable directory required}"
base=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
fmt=213b0c311d43d9e4e118c4194d90b493cf4de68e
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$1" && pwd)
out=$(realpath -m -- "$2")
test ! -e "$out" || { echo "refusing to overwrite existing directory" >&2; exit 2; }
mkdir -p "$out/src" "$out/upstream"
export PYTHONDONTWRITEBYTECODE=1 CARGO_NET_OFFLINE=true GIT_NO_LAZY_FETCH=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$out/target}"
git -C "$repo" archive "$base" Cargo.toml Cargo.lock .cargo core app/Cargo.toml app/src/main.rs server/Cargo.toml server/src/lib.rs data lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/initiatives/weights.json lab/world-v6/80-social/run.rs | tar -xf - -C "$out/src"
git -C "$repo" archive "$fmt" lab/mind-benchmark/211 | tar -xf - -C "$out/upstream"
up="$out/upstream/lab/mind-benchmark/211/validate"
mkdir -p "$out/src/core/examples"
cp "$here/probe.rs" "$out/src/core/examples/bench217.rs"
cd "$here"
python3 -B manifest.py check
if python3 -B evaluate.py tamper .; then echo 'bad report accepted' >&2; exit 1; else code=$?; test "$code" -eq 2; fi
python3 -B tests.py
python3 -B "$up" corpus public.jsonl dev-key.jsonl
python3 -B "$up" rows coverage coverage.jsonl
(cd "$out/src" && cargo build --locked --offline -p aiworld-core --example bench217 -j 1)
python3 -B evaluate.py generate "$out/results" "$CARGO_TARGET_DIR/debug/examples/bench217" "$out/src/data/world/kyiv-2019"
python3 -B evaluate.py check "$out/results"
for f in public.jsonl dev-key.jsonl jobs.jsonl matrix.json actions.json coverage.jsonl outcomes.json fixture-contracts.json; do cmp -- "$f" "$out/results/$f"; done
echo 'Matched eight regenerated files, including 36 career forks, 72 utterances and eight coverage rows.'

