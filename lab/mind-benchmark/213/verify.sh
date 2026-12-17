#!/usr/bin/env bash
set -euo pipefail
# REPO must contain exact Git objects. OUT must not exist; inputs are never changed.
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "${1:?usage: bash verify.sh REPO NEW_OUTPUT [--corrupt]}" && pwd)
out=${2:?required output directory}; mkdir "$out"; out=$(cd "$out" && pwd)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
base=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
fmt=213b0c311d43d9e4e118c4194d90b493cf4de68e
corpus=45e4cb9fc1c4dc345bd98eec875961f9880f5393
for rev in "$base" "$fmt" "$corpus"; do git -C "$repo" cat-file -e "$rev^{commit}"; done
git -C "$repo" archive "$base" Cargo.toml Cargo.lock .cargo core app/Cargo.toml app/src/main.rs server/Cargo.toml server/src/lib.rs data lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/initiatives/weights.json | tar -x -C "$work"
git -C "$repo" archive "$fmt" lab/mind-benchmark/211 | tar -x -C "$work"
git -C "$repo" archive "$corpus" lab/mind-benchmark/212 | tar -x -C "$work"
mkdir -p "$work/core/examples"; cp "$here/probe.rs" "$work/core/examples/bench213.rs"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$work/target}
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 PYTHONDONTWRITEBYTECODE=1
cargo build --manifest-path "$work/Cargo.toml" --locked --offline -j2 -p aiworld-core --example bench213
src="$work/lab/mind-benchmark/212"; validator="$work/lab/mind-benchmark/211/validate"
python3 -B "$validator" corpus "$src/public.jsonl" "$src/dev-key.jsonl"
python3 -B "$here/evaluate.py" "$CARGO_TARGET_DIR/debug/examples/bench213" "$work/data/world/kyiv-2019" "$src" "$out" "${@:3}"
python3 -B "$validator" rows scores "$out/scores.jsonl"
python3 -B "$here/test213.py" "$out" "$src"
cmp "$out/scores.jsonl" "$here/scores.jsonl"
cmp "$out/evidence.jsonl" "$here/evidence.jsonl"

