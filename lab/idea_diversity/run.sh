#!/usr/bin/env bash
# Запуск из любой папки checkout. Никаких файлов мира на диске.
set -euo pipefail
cd "$(dirname "$0")/../.."
lab=lab/idea_diversity
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export PYTHONDONTWRITEBYTECODE=1
rev=2cc6bf04f07b64be7f043143ec9de5efed4d6540
if [[ -z ${AUDIT_ROOT:-} ]]; then
    if ! git cat-file -e "$rev:lab/idea_audit" 2>/dev/null; then
        git fetch --no-tags origin refs/pull/10/head
    fi
    export AUDIT_ROOT="$tmp/audit"
    mkdir -p "$AUDIT_ROOT/lab/idea_audit"
    git archive "$rev:lab/idea_audit" | tar -x -C "$AUDIT_ROOT/lab/idea_audit"
fi
python3 -m unittest discover -s "$lab" -v
rustfmt --edition 2024 --check core/examples/idea_diversity.rs
opts=(--locked --config 'profile.dev.package.aiworld-core.opt-level=1' -p aiworld-core)
cargo test "${opts[@]}" --lib initiatives::ideas >&2
cargo test "${opts[@]}" --test initiatives --test initiative_integration >&2
cargo test "${opts[@]}" --example idea_diversity >&2
if [[ ${1:-} == --v2 ]]; then
    shift
    for seed in 17101 95101 96701; do
        worlds=12
        if [[ $seed == 96701 ]]; then worlds=18; fi
        cargo run "${opts[@]}" --example idea_diversity -- \
            --v2 --seed "$seed" --worlds "$worlds" > "$tmp/$seed.jsonl"
    done
    python3 "$lab/compare_v2.py" "$tmp/17101.jsonl" "$tmp/95101.jsonl" "$tmp/96701.jsonl" "$@"
else
    for seed in 17101 95101; do
        cargo run "${opts[@]}" --example idea_diversity -- --seed "$seed" > "$tmp/$seed.jsonl"
    done
    python3 "$lab/compare.py" "$tmp/17101.jsonl" "$tmp/95101.jsonl" "$@"
fi
