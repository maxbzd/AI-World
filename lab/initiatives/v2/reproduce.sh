#!/usr/bin/env bash
# From repo root. Keep raw shards outside Git, never replace the published run.
set -euo pipefail
here=lab/initiatives/v2
if (( $# > 1 )) || [[ ! -f "$here/protocol.json" ]]; then
    echo "Usage from repo root: bash $here/reproduce.sh [new-directory]" >&2
    exit 2
fi
if (( $# )); then
    out=$1
else
    out=$(mktemp -d)/forecast-v2
fi
if [[ -e "$out" ]]; then
    echo "Output already exists: $out" >&2
    exit 2
fi
printf 'Experiment directory: %s\n' "$out"
export CARGO_PROFILE_DEV_DEBUG=0
flags=(--locked -p aiworld-core --example initiative_dataset
       --config 'profile.dev.package."*".opt-level=2'
       --config 'profile.dev.package.aiworld-core.opt-level=2')
cargo build "${flags[@]}"
cargo test "${flags[@]}"
python3 -m unittest lab.initiatives.test_train lab.initiatives.v2.test_forecast
python3 -m lab.initiatives.v2.generate "$out" --jobs "${JOBS:-2}" \
    --exe "${CARGO_TARGET_DIR:-target}/debug/examples/initiative_dataset"
python3 -m lab.initiatives.v2.experiment "$out"
python3 - "$here" "$out" <<'PY'
from pathlib import Path
import json
import sys

expected, actual = [json.loads((Path(d)/"manifest.json").read_text()) for d in sys.argv[1:]]
for field in ("shards_sha256", "counts", "source_sha256"):
    if actual[field] != expected[field]:
        raise SystemExit(f"Mismatch: {field}")
print("All raw SHA-256 values, sample sizes and sources match.")
for name, digest in expected["result_sha256"].items():
    if digest != actual["result_sha256"][name]:
        raise SystemExit(f"Different result: {name}. Check Python, BLAS, CPU and package versions.")
print("All result SHA-256 values match.")
PY
