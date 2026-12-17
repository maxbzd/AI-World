#!/bin/sh
# Usage: sh build.sh /path/to/AI-World /fresh/build-root
set -eu
P=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
REPO=$(CDPATH='' cd -- "$1" && pwd)
mkdir "$2"; OUT=$(CDPATH='' cd -- "$2" && pwd)
B=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
V=213b0c311d43d9e4e118c4194d90b493cf4de68e
mkdir "$OUT/src" "$OUT/contract"
git -C "$REPO" archive --format=tar --output="$OUT/game.tar" "$B" Cargo.toml Cargo.lock core app server data .cargo lab/initiatives/weights.json lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/world-v6/80-social/run.rs
tar -xf "$OUT/game.tar" -C "$OUT/src"
git -C "$REPO" archive --output="$OUT/contract.tar" "$V" lab/mind-benchmark/211
tar -xf "$OUT/contract.tar" -C "$OUT/contract"
cp "$P/driver.rs" "$OUT/src/core/examples/bench223.rs"
cd "$OUT/src"
CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_OPT_LEVEL=1 CARGO_PROFILE_DEV_DEBUG=0 CARGO_TARGET_DIR="$OUT/target" cargo build --locked --offline -j2 -p aiworld-core --example bench223
if [ "${WITH_UI:-0}" = 1 ]; then
  git -C "$REPO" archive --output="$OUT/ui.tar" "$B" viewer
  tar -xf "$OUT/ui.tar" -C "$OUT/src"
  CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_OPT_LEVEL=1 CARGO_PROFILE_DEV_DEBUG=0 CARGO_TARGET_DIR="$OUT/target" cargo build --locked --offline -j2 -p aiworld-server --bin aiworld-server
fi
