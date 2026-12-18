#!/bin/bash
# Use a clean detached checkout, a warm offline Cargo registry and Git objects from fix-lock.
# This script never fetches, merges, changes a ref, starts an external job, or uses a user's save.
set -euo pipefail
root=$(git rev-parse --show-toplevel)
me="$root/lab/mind-first-run/243"
case "${1:-}" in base|candidate) mode=$1;; *) echo "usage: reproduce.sh base|candidate NEW_SCRATCH_DIR" >&2; exit 2;; esac
scratch=${2:?new scratch directory}; mkdir "$scratch"; scratch=$(cd "$scratch" && pwd)
head=$(git -C "$root" rev-parse HEAD)
base=0c489d9a5208e2b533baa528bb492a052d0966ab
sha=$head; flag=()
if [[ $mode = base ]]; then sha=$base; flag=(--base); fi
src="$scratch/source"; export CARGO_TARGET_DIR="$scratch/target" CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 CARGO_NET_OFFLINE=true CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 RUST_TEST_THREADS=2 MALLOC_ARENA_MAX=1 PYTHONDONTWRITEBYTECODE=1
# Do not materialize unrelated historical assets/labs from a partial clone.
git -C "$root" worktree add --detach --no-checkout "$src" "$sha"
git -C "$src" sparse-checkout set --cone .cargo core app server viewer/app viewer/vendor viewer/menu viewer/plates viewer/kyiv data/world/cities data/world/kyiv-2019 data/initiative-needs data/initiative-needs-atlas data/taxonomy docs/initiatives lab/idea_diversity lab/initiatives lab/invention lab/world_sketch lab/fork_lab lab/world-v6/80-social lab/mind-first-run/243
git -C "$src" checkout --detach "$sha"
cd "$src"
git cat-file -e 2fe314955f0405b5f81cbdafad201d9d32138780^{commit}
git show 2fe314955f0405b5f81cbdafad201d9d32138780:lab/mind-benchmark/218/probe.rs > core/examples/probe243.rs
test "$(git hash-object core/examples/probe243.rs)" = e046f6393e52414194c243ae6e62c5d6187b03b0
cargo build --offline --locked -j1 -p aiworld-core --bin aiworld --example probe243
cargo build --offline --locked -j1 -p aiworld-app --bin AIWorld
target="$CARGO_TARGET_DIR/debug"
python3 -B "$me/controls.py" "${flag[@]}" "$src" "$target/examples/probe243" "$target/aiworld" | tee "$scratch/controls.json"
god=280545b96b44ccacdd4d0ec5cb680f0da2eba48e
git show "$god:lab/mind-first-run/241/check.py" > "$scratch/check241.py"
export CHROMIUM=${CHROMIUM:-$(command -v chromium)}
ui=(); if [[ $mode = base ]]; then ui=(--baseline); else
    cargo test --offline --locked -j1 -p aiworld-core --test settlement238 joint243 -- --nocapture | tee "$scratch/joint.log"
fi
python3 -B "$scratch/check241.py" "${ui[@]}" --root "$src" --bin "$target/AIWorld" --seed 243031 | tee "$scratch/desktop.json"
# Scope: all binary/lib targets + integration tests of the three packages. No failures skipped.
cargo test --offline --locked -j1 --workspace --lib --bins --tests --no-fail-fast | tee "$scratch/workspace.log"
# No persistent checkout, branch changes or save migration. The operator retains scratch logs/targets.
# For cleanup remove the generated example, then 'git worktree remove <scratch>/source'.
