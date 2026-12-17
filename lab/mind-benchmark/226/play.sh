#!/bin/bash
set -euo pipefail
# repo with pinned git objects, new unused output directory, optional reusable target dir
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "${1:?checkout with pinned ec87e991}" && pwd); mkdir "${2:?new result dir}"; out=$(cd "$2" && pwd)
base=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
src="$out/src"; mkdir "$src"; git -C "$repo" archive "$base" Cargo.toml Cargo.lock .cargo core app/Cargo.toml app/src/main.rs server/Cargo.toml server/src/lib.rs data lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/initiatives/weights.json | tar -x -C "$src"
cp "$here/play.rs" "$src/core/examples/bench226.rs"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$out/build} CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cargo build --manifest-path "$src/Cargo.toml" --offline --locked -j1 -p aiworld-core --example bench226
"$CARGO_TARGET_DIR/debug/examples/bench226" "$src/data/world/kyiv-2019" "$out/worlds" "$here/actions.json" > "$out/core.jsonl"
