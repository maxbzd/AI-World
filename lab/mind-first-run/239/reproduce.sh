#!/usr/bin/env bash
# Run from the PR checkout. Input is an EMPTY scratch directory, never a save.
set -euo pipefail
root=$(git rev-parse --show-toplevel); cd "$root"
dest=${1:?provide an empty scratch directory}; mkdir -p "$dest"; dest=$(cd "$dest" && pwd)
[[ -z $(ls -A "$dest") ]] || { echo "scratch directory must be empty" >&2; exit 2; }
base=0c489d9a5208e2b533baa528bb492a052d0966ab
ref218=2fe314955f0405b5f81cbdafad201d9d32138780
head=$(git rev-parse HEAD)
p=lab/mind-first-run/239
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
[[ $(git rev-parse "$head:data") == "$(git rev-parse "$base:data")" ]]
mkdir "$dest/static"; git archive "$base" data/initiative-needs data/initiative-needs-atlas data/taxonomy data/world/kyiv-2019 \
  data/world/cities data/world/migration.toml data/world/start_cities.toml | tar -x -C "$dest/static"
extract(){
  local ref=$1 path=$2
  mkdir "$path"; git archive "$ref" .cargo Cargo.toml Cargo.lock core app server lab/idea_diversity lab/initiatives \
    lab/world-v6/80-social lab/study-v1.json lab/fixtures.json | tar -x -C "$path"
  ln -s "$dest/static/data" "$path/data"
}
extract "$base" "$dest/base"
git show "$ref218:lab/mind-benchmark/218/probe.rs" > "$dest/base/core/examples/bench218_temp.rs"
[[ $(git hash-object "$dest/base/core/examples/bench218_temp.rs") == e046f6393e52414194c243ae6e62c5d6187b03b0 ]]
export CARGO_TARGET_DIR="$dest/private-target"
cargo build --manifest-path "$dest/base/Cargo.toml" -j1 --locked --offline -p aiworld-core --example bench218_temp --bin aiworld
if "$CARGO_TARGET_DIR/debug/aiworld" --help | grep -q transfer-scope; then echo "incorrect baseline" >&2; exit 1; fi
probe="$dest/probe218"; cp "$CARGO_TARGET_DIR/debug/examples/bench218_temp" "$probe"
cargo clean --offline --locked --manifest-path "$dest/base/Cargo.toml" -p aiworld-core
extract "$head" "$dest/candidate"
git archive "$head" "$p" | tar -x -C "$dest/candidate"
cargo build --manifest-path "$dest/candidate/Cargo.toml" -j1 --locked --offline -p aiworld-core --bin aiworld
python3 "$dest/candidate/$p/before.py" "$probe" > "$dest/before.json"
python3 "$dest/candidate/$p/verify.py" "$CARGO_TARGET_DIR/debug/aiworld" "$probe" > "$dest/after.json"
diff -u "$dest/candidate/$p/before.json" "$dest/before.json"
diff -u "$dest/candidate/$p/after.json" "$dest/after.json"
cargo test --manifest-path "$dest/candidate/Cargo.toml" -j1 --locked --offline -p aiworld-core --test personal --test scale_replay
echo "PASS base=$base head=$head witness=$ref218 (all commands exit 0)"
