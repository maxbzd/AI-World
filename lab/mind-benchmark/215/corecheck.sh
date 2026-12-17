#!/usr/bin/env bash
# Isolated harness ONLY: one compile-time re-export to reach the actual private search.
set -eu -o pipefail
repo=$(cd "${1:?pass full git checkout with exact base object}" && pwd)
out=${2:?pass new output directory}
mkdir "$out"; out=$(cd "$out" && pwd)
here=$(cd "$(dirname "$0")" && pwd); base=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
mkdir "$out/src"
git -C "$repo" archive "$base" Cargo.toml Cargo.lock .cargo core server/Cargo.toml server/src/lib.rs app/Cargo.toml app/src/main.rs data lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/initiatives/weights.json | tar -x -C "$out/src"
printf '\n#[doc(hidden)] pub use recall::search as bench215_search;\n' >> "$out/src/core/src/lib.rs"
mkdir -p "$out/src/core/examples"; cp "$here/probe.rs" "$out/src/core/examples/bench215.rs"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$out/target}
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cargo build --manifest-path "$out/src/Cargo.toml" --offline --locked -j1 -p aiworld-core --example bench215
"$CARGO_TARGET_DIR/debug/examples/bench215" "$out/src/data/world/kyiv-2019" "$out/synthetic.sqlite" >"$out/core.json"
cmp "$here/core.json" "$out/core.json"
