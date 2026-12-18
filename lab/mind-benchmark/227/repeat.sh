#!/bin/sh
# Offline, idempotent for unchanged sources; refuse preexisting output.
set -eu
: "${P457:?python for torch2.6.0+cpu/transformers4.57.3}" "${P581:?python for torch2.6.0+cpu/transformers5.8.1}" "${INPUTS:?hash-checked input directory}" "${SNAPSHOTS:?tokenizer/config root, no weights required}" "${OUT:?new directory}"
[ ! -e "$OUT" ] || { echo 'use a new OUT, no overwrite' >&2; exit 2; }
mkdir "$OUT"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=""
cd "$(dirname "$0")"
expected2() {
    if "$P457" -B probe.py "$@" >"$OUT/expected-error.txt" 2>&1; then echo 'negative unexpectedly passed' >&2; exit 1; else code=$?; fi
    [ "$code" = 2 ] || { cat "$OUT/expected-error.txt"; exit 1; }
}
expected2 --red
grep -q 'mask/target' "$OUT/expected-error.txt"
expected2 --device gpu
grep -q 'training disabled' "$OUT/expected-error.txt"
expected2 --mode qlora
grep -q 'training disabled' "$OUT/expected-error.txt"
expected2 --mode full
grep -q 'training disabled' "$OUT/expected-error.txt"
for i in 0 1 2 3; do
    P="$P581"; [ "$i" != 0 ] || P="$P457"
    "$P" -B probe.py --inputs "$INPUTS" --snapshots "$SNAPSHOTS" --index "$i" --out "$OUT/$i"
    cmp "$OUT/$i/report.json" "evidence/profile-$i.json"
done
"$P457" -B validate.py

