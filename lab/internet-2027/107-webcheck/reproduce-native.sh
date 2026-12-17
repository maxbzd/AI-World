#!/usr/bin/env bash
set -euo pipefail
D="$PWD/lab/internet-2027/107-webcheck"
out=$(realpath -m -- "${1:?new output folder outside the checkout}")
[[ "$out/" != "$PWD/"* ]]
test -z "$(git status --porcelain)"
mkdir -- "$out"
export PYTHONDONTWRITEBYTECODE=1 CARGO_TARGET_DIR="$out/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 AIWORLD_PREVIEW=1
export AIWORLD_BINARY="$CARGO_TARGET_DIR/debug/AIWorld"
# The old controls imported by the harness expect BASE; the native run never uses it.
export BASE="$AIWORLD_BINARY"
node --test "$D/archive.test.mjs" > "$out/node.txt"
git rev-parse HEAD > "$out/commit.txt"
python3 "$D/assemble.py" --native "$out/joint"
cd "$out/joint"
python3 lab/internet-2027/99-baseline/audit.py --month > "$out/january.json" && exit 1
test $? -eq 2
cargo build --locked -p aiworld-app --bin AIWorld -p aiworld-core --example owner107
sha256sum "$AIWORLD_BINARY" "$CARGO_TARGET_DIR/debug/examples/owner107" > "$out/binaries.sha256"
python3 "$D/native.py" --seed 107961 > "$out/first.jsonl"
python3 "$D/native.py" --seed 107981 --shots "$out/screens" > "$out/independent.jsonl"
python3 - "$out" <<'PY'
import hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1])
(p/'screens.json').write_text(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest()
     for f in sorted((p/'screens').glob('*.jpg'))},indent=2)+'\n')
PY
python3 "$D/native_audit.py" --evidence "$out"
