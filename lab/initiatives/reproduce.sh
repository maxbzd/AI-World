#!/usr/bin/env bash
# From the repository root. Never overwrite the published coefficients or raw shards.
set -euo pipefail
if (( $# )); then
    out=$1
    mkdir -- "$out"
else
    out=$(mktemp -d)
fi
set -o noclobber
printf 'Experiment directory: %s\n' "$out"
{
    printf 'checkout %s\n' "$(git rev-parse HEAD)"
    printf 'core/src %s\n' "$(git rev-parse HEAD:core/src)"
    printf 'data/world/kyiv-2019 %s\n' "$(git rev-parse HEAD:data/world/kyiv-2019)"
    git status --short -- core/src core/Cargo.toml Cargo.toml Cargo.lock data/world/kyiv-2019
    sha256sum core/examples/initiative_dataset.rs core/Cargo.toml Cargo.toml Cargo.lock lab/initiatives/train.py
    rustc --version
    python3 --version
    echo 'seed=9101..9300 pilot=8 worlds=200 people=16 weeks=78 horizon_weeks=26'
} > "$out/manifest.txt"

cargo build --locked -p aiworld-core --example initiative_dataset \
    --config 'profile.dev.package.aiworld-core.opt-level=2'
exe="${CARGO_TARGET_DIR:-target}/debug/examples/initiative_dataset"
"$exe" --seed 9101 --worlds 8 --people 16 --weeks 78 > "$out/pilot.jsonl"
python3 lab/initiatives/train.py --check-only "$out/pilot.jsonl"
"$exe" --seed 9109 --worlds 192 --people 16 --weeks 78 > "$out/rest.jsonl"
python3 lab/initiatives/train.py "$out/pilot.jsonl" "$out/rest.jsonl" --out "$out"
