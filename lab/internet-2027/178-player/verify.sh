#!/usr/bin/env bash
# Run in a clean checkout. Outputs go outside the repo; no mutation of a real save.
set -euo pipefail
: "${CHROMIUM:?Set CHROMIUM to the local browser binary}"
: "${EVIDENCE:?Set EVIDENCE to a new output directory}"
mkdir -p "$EVIDENCE"
git rev-parse HEAD > "$EVIDENCE/tested-sha.txt"
test -z "$(git status --porcelain -- core server viewer lab/internet-2027/178-player)"
cargo --version | tee "$EVIDENCE/cargo.txt"
export AIWORLD_178_INCOMING_FIXTURE="$EVIDENCE/seed178117.db"
test ! -e "$AIWORLD_178_INCOMING_FIXTURE"
cargo test --offline --locked -p aiworld-core --test player178 | tee "$EVIDENCE/core.log"
cargo build --offline --locked -p aiworld-core --bin aiworld -p aiworld-server --bin aiworld-server
python3 lab/internet-2027/178-player/ui_failures.py --chromium "$CHROMIUM" | tee "$EVIDENCE/transport.json"
python3 lab/internet-2027/178-player/e2e.py --engine "${CARGO_TARGET_DIR:-target}/debug/aiworld" --server "${CARGO_TARGET_DIR:-target}/debug/aiworld-server" --chromium "$CHROMIUM" --out "$EVIDENCE/live" --seed "${SEED:-17863}"

python3 lab/internet-2027/178-player/incoming.py --engine "${CARGO_TARGET_DIR:-target}/debug/aiworld" --server "${CARGO_TARGET_DIR:-target}/debug/aiworld-server" --chromium "$CHROMIUM" --out "$EVIDENCE/incoming"
