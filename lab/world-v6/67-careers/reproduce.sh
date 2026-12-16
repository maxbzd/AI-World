#!/usr/bin/env bash
# From the repository root. No API calls, no existing worlds or result directories.
set -euo pipefail
[ -f core/examples/careers67.rs ] || { echo 'Run at repository root'; exit 1; }
lab=lab/world-v6/67-careers
mkdir "${1:?new result directory}"
out=$(cd "$1" && pwd)
export AIWORLD_IDENTITY=off
unset AIWORLD_CAREERS AIWORLD_EVENINGS
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_RELEASE_LTO=false
export CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
c67() {
    cargo --config 'profile.release.package.aiworld-core.opt-level=0' \
          --config 'profile.release.package.aiworld-core.codegen-units=256' "$@"
}
c67 build --offline --locked --release -p aiworld-core --example careers67
exe="${CARGO_TARGET_DIR:-target}/release/examples/careers67"
"$exe" dev > "$out/dev.jsonl"
python3 "$lab/summary.py" dev < "$out/dev.jsonl" > "$out/dev.json"
choice=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["choice"])' "$out/dev.json")
case "$choice" in one|two) ;; *) echo 'No eligible variant'; exit 1;; esac
for kind in owner demo check; do
    "$exe" "$kind" "$choice" > "$out/$kind.jsonl"
done
python3 "$lab/summary.py" check "$choice" < "$out/check.jsonl" > "$out/check.json"
python3 "$lab/evidence.py" table < "$out/check.jsonl" > "$out/pairs.csv"
python3 "$lab/evidence.py" traces < "$out/check.jsonl" > "$out/traces.json"
for kind in dev owner demo check; do python3 "$lab/audit.py" < "$out/$kind.jsonl"; done
cat "$out/check.json"
