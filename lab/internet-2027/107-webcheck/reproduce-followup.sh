#!/usr/bin/env bash
# Prerequisites and exact pins: FOLLOWUP.md. This is a test, not an installer.
set -euo pipefail
root=$PWD
D=$root/lab/internet-2027/107-webcheck
out=$(realpath -m -- "${1:?new folder outside the checkout}")
[[ "$out/" != "$root/"* ]]
test -z "$(git status --porcelain)"
git diff --check
mkdir -- "$out"
export PYTHONDONTWRITEBYTECODE=1 CARGO_TARGET_DIR="$out/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 AIWORLD_PREVIEW=1
export AIWORLD_BINARY="$CARGO_TARGET_DIR/debug/AIWorld" BASE="$out/base"
git rev-parse HEAD >"$out/commit.txt"
node --test "$D/archive.test.mjs" > "$out/unit.txt"
python3 "$D/assemble.py" --follow-up "$out/joint"
# Rust source of #107 itself is still unchanged relative to R6.
git diff --exit-code 5f3e190d7498f94ad6a0635a7e2181822f46b224 HEAD -- core app server Cargo.toml Cargo.lock
cargo build --locked -p aiworld-app --bin AIWorld
cp "$AIWORLD_BINARY" "$BASE"
python3 "$D/preflight.py" >"$out/preflight.txt"
python3 "$D/ui_fixture.py" >"$out/fixture.txt"
cd "$out/joint"
python3 lab/internet-2027/99-baseline/audit.py --month >"$out/january.json" && exit 1
test $? -eq 2
cargo clean --locked -p aiworld-core -p aiworld-app -p aiworld-server
cargo build --locked -p aiworld-app --bin AIWorld -p aiworld-core --example owner107
sha256sum "$BASE" "$AIWORLD_BINARY" "$CARGO_TARGET_DIR/debug/examples/owner107" >"$out/binaries.sha256"
python3 "$D/followup.py" --seed 107751 > "$out/first.jsonl"
python3 "$D/followup.py" --seed 107861 --shots "$out/screens" > "$out/independent.jsonl"
python3 - "$out" <<'PY'
import hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1])
(p/'screens.json').write_text(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest()
    for f in sorted((p/'screens').glob('*.jpg'))},indent=2)+'\n')
PY
python3 "$D/followup_audit.py" --evidence "$out"
