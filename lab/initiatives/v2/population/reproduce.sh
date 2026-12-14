#!/usr/bin/env bash
# Run from repository root. The first v2 experiment and its artifacts stay unchanged.
set -euo pipefail
here=lab/initiatives/v2/population
module=lab.initiatives.v2.population
if (( $# > 1 )) || [[ ! -f "$here/protocol.json" ]]; then
    echo "Usage from repo root: bash $here/reproduce.sh [new-directory]" >&2
    exit 2
fi
if (( $# )); then
    out=$1
else
    out=$(mktemp -d)/population
fi
if [[ -e "$out" ]]; then
    echo "Output already exists: $out" >&2
    exit 2
fi
printf 'Population experiment directory: %s\n' "$out"
python3 -c 'from lab.initiatives.v2.population.data import check_sources; check_sources()'
python3 -c 'from lab.initiatives.v2.population.experiment import environment; environment()'
python3 -m unittest discover -s lab/initiatives
export CARGO_PROFILE_DEV_DEBUG=0
flags=(--locked -p aiworld-core --example initiative_dataset
       --config 'profile.dev.package."*".opt-level=2'
       --config 'profile.dev.package.aiworld-core.opt-level=2')
cargo build "${flags[@]}"
cargo test "${flags[@]}"
python3 -m "$module.data" "$out" --jobs "${JOBS:-2}" \
    --exe "${CARGO_TARGET_DIR:-target}/debug/examples/initiative_dataset"
python3 -m "$module.experiment" "$out"
python3 -m "$module.experiment" --verify "$out"
