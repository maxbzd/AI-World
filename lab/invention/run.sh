#!/usr/bin/env bash
# №18. Disposable synthetic worlds; no HTTP or player databases.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONDONTWRITEBYTECODE=1 AIWORLD_INVENTIONS=off AUDIT_ROOT=$PWD
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
opts=(--locked --config 'profile.dev.package.aiworld-core.opt-level=1' -p aiworld-core)
python3 -m unittest discover -s lab/invention >&2
cargo test "${opts[@]}" --lib initiative >&2
cargo test "${opts[@]}" --example invention >&2
AIWORLD_INVENTIONS=open cargo test "${opts[@]}" --example invention demo::tests >&2
run() { cargo run "${opts[@]}" --example invention -- "$@"; }
run --demo >&2
run --try-reply 'Сверить жетоны в двух группах' <lab/invention/reply.json >&2
cargo run "${opts[@]}" --example idea_diversity -- --v2 --seed 183201 --worlds 12 >"$out/reference.jsonl"
for arm in a b2 c; do
    if [[ "$arm" == c ]]; then export AIWORLD_INVENTIONS=open; fi
    run --arm "$arm" --seed 183201 --worlds 12 >"$out/$arm.jsonl"
done
python3 lab/invention/assess.py "$out" --blind "$out" --reference "$out/reference.jsonl" >"$out/report.json"
for file in blind.tsv key.tsv report.json; do
    cmp "lab/invention/$file" "$out/$file"
done
cat "$out/report.json"
