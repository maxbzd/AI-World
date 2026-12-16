#!/usr/bin/env bash
# Run from checkout root. Fresh external directory only, no personal profiles.
set -euo pipefail
root=$PWD
D=$root/lab/internet-2027/107-webcheck
out=$(realpath -m -- "${1:?supply a new folder outside the checkout}")
if [[ "$out/" == "$root/"* ]]; then echo "Choose an external folder" >&2; exit 1; fi
mkdir -- "$out"
export PYTHONDONTWRITEBYTECODE=1
export CARGO_TARGET_DIR="$out/target" CARGO_PROFILE_DEV_DEBUG=0 CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export BASE="$out/base" AIWORLD_BINARY="$CARGO_TARGET_DIR/debug/AIWorld" AIWORLD_PREVIEW=1
git diff --check
git rev-parse HEAD >"$out/commit.txt"
node --test "$D/archive.test.mjs" >"$out/unit.txt"
python3 "$D/assemble.py" "$out/joint"
(
  cd "$out/joint"
  python3 lab/internet-2027/99-baseline/audit.py --month >"$out/january.json" && exit 1
  test $? -eq 2
)
# Build the true baseline, not a locally modified Rust tree.
mkdir "$out/original"
git archive 5f3e190d7498f94ad6a0635a7e2181822f46b224 Cargo.toml Cargo.lock .cargo core server app providers.toml \
  data/world/{kyiv-2019,cities,migration.toml,start_cities.toml} data/initiative-needs data/initiative-needs-atlas \
  lab/fork_lab lab/initiatives/weights.json lab/idea_diversity lab/study-v1.json lab/fixtures.json \
  'lab/world-v6/80-social/*.rs' viewer ':(exclude)viewer/data' | tar -x -C "$out/original"
(
  cd "$out/original"
  cargo build --locked -p aiworld-app --bin AIWorld
  cp "$AIWORLD_BINARY" "$BASE"
  python3 "$D/baseline.py" 107001 107002 107003 >"$out/base.jsonl"
  cmp "$D/base.jsonl" "$out/base.jsonl"
)
python3 "$D/preflight.py" >"$out/preflight.txt"
python3 "$D/ui_fixture.py" >"$out/ui_fixture.txt"
cd "$out/joint"
cargo clean -p aiworld-core -p aiworld-app -p aiworld-server --locked
cargo build --locked -p aiworld-app --bin AIWorld -p aiworld-core --example owner107
sha256sum "$BASE" "$AIWORLD_BINARY" "$CARGO_TARGET_DIR/debug/examples/owner107" >"$out/binaries.sha256"
python3 "$D/consent.py" 107009 107901 107902 >"$out/consent.jsonl"
python3 "$D/route.py" --seed 107001 >"$out/pilot.jsonl"
python3 "$D/route.py" --seed 107501 --shots "$out/screens" >"$out/clean.jsonl"
python3 - "$out" <<'PY'
import hashlib, json, sys
from pathlib import Path
p=Path(sys.argv[1])
(p/'screens.json').write_text(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest()
    for f in sorted((p/'screens').glob('*.jpg'))},indent=2)+'\n')
PY
python3 "$D/audit.py" --evidence "$out"
