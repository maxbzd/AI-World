#!/usr/bin/env bash
# At repository root; outputs are never written into the published experiment.
set -euo pipefail
here=lab/choice_long
if [[ $# != 1 || -e "$1" || ! -f "$here/protocol.json" ]]; then
  echo "From repository root: bash $here/reproduce.sh <new-directory>" >&2
  exit 2
fi
mkdir -p "$1"
out=$(cd "$1" && pwd)
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
flags=(--locked -p aiworld-core --config 'profile.dev.package."*".opt-level=2'
       --config 'profile.dev.package.aiworld-core.opt-level=2')
cargo check --locked --workspace
cargo test "${flags[@]}" --example choice_lab --example choice_long --test personal --test studio_next
cargo build "${flags[@]}" --example choice_lab --example choice_long
exe="${CARGO_TARGET_DIR:-target}/debug/examples/choice_long"
python3 -m unittest discover -s "$here"
python3 "$here/sample.py" "$out/data" "$exe"
python3 "$here/experiment.py" train "$out/data" "$out/model"
for file in weights.json seal.json fixtures.json; do
  cmp "$out/model/$file" "$here/$file"
done
python3 "$here/sample.py" "$out/data" "$exe" --closed
python3 "$here/experiment.py" evaluate "$out/data" "$out/result"
cmp "$out/result/evaluation.json" "$here/evaluation.json"
python3 "$here/adviser.py" "$exe" --seed 2402001 > "$out/observer.json"
python3 - "$out" <<'PY'
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
observed = json.loads((root/"observer.json").read_text())
world = json.loads((root/"data/validation.jsonl").read_text().splitlines()[0])
if (observed["journal"] != world["journal"] or observed["ordinary"] != world["input"]["ordinary"]
        or sorted(observed["advice"]) != ["contact", "skill", "wellbeing"]):
    raise SystemExit("Observer differs from ordinary run")
print("Verified training and evaluation artifacts, all world series and observer journal.")
PY
