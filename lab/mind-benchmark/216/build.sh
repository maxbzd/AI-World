#!/bin/sh
set -eu
repo=$(cd "$1" && pwd)
out=$2
mkdir "$out"
cd "$out"; here=$(pwd)
git -C "$repo" archive ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3 Cargo.lock Cargo.toml core app/Cargo.toml app/src server/Cargo.toml server/src data/world data/initiative-needs data/initiative-needs-atlas lab/fixtures.json lab/idea_diversity lab/initiatives/weights.json lab/study-v1.json lab/world-v6/80-social | tar xf -
cp "$repo/lab/mind-benchmark/216/social216.rs" core/examples/social216.rs
CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked --offline -p aiworld-core --example social216
