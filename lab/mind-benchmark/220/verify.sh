#!/usr/bin/env bash
# Source repo must contain exact objects. Output must be a NEW directory.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd); repo=$(cd "${1:?REPO containing both pinned refs}" && pwd)
python3 -B "$d/manifest.py" | cmp - "$d/manifest.json"
mkdir "${2:?new output directory}"; o=$(cd "$2" && pwd)
b=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
s=213b0c311d43d9e4e118c4194d90b493cf4de68e
mkdir "$o/base" "$o/contract"
git -C "$repo" archive "$b" Cargo.toml Cargo.lock core app/Cargo.toml app/src/main.rs server/Cargo.toml server/src/lib.rs data .cargo lab/initiatives/weights.json lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/world-v6/80-social/run.rs | tar -x -C "$o/base"
git -C "$repo" archive "$s" lab/mind-benchmark/211 | tar -x -C "$o/contract"
mkdir -p "$o/base/core/examples"; cp "$d/probe.rs" "$o/base/core/examples/bench220.rs"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$o/target} CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cargo build --manifest-path "$o/base/Cargo.toml" --offline --locked -j1 -p aiworld-core --example bench220
exe="$CARGO_TARGET_DIR/debug/examples/bench220"; pack="$o/base/data/world/kyiv-2019"
if [[ ${3:-} == --corrupt ]]; then exec python3 -B "$d/series.py" "$exe" "$pack" "$o/broken" --corrupt; fi
python3 -B "$d/test220.py"
python3 -B "$d/mutants.py"
python3 -B "$d/series.py" "$exe" "$pack" "$o/run"
python3 -B "$o/contract/lab/mind-benchmark/211/validate" rows coverage "$o/run/coverage.jsonl"
for n in skill-trace coverage mechanic-gaps; do cmp "$d/$n.jsonl" "$o/run/$n.jsonl"; done
