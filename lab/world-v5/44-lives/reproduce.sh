#!/usr/bin/env bash
# From repository root: bash lab/world-v5/44-lives/reproduce.sh /new/output/directory [offset]
set -euo pipefail
root=$(git rev-parse --show-toplevel)
cd "$root"
base=86012594a125a26329bc48994f3e4eafa3d65279
lab="$root/lab/world-v5/44-lives"
mkdir "${1:?supply a new, non-existing directory}"
out=$(cd "$1" && pwd)
offset=${2:-0}
# Use exactly the same read-only census probe on the old engine.
mkdir "$out/base"
git archive "$base" Cargo.toml Cargo.lock core app server \
  data/initiative-needs data/initiative-needs-atlas data/taxonomy \
  data/world/kyiv-2019 data/world/cities data/world/migration.toml data/world/start_cities.toml \
  lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/initiatives | tar -x -C "$out/base"
cp core/examples/lives44_census.rs "$out/base/core/examples/"
# Identically named path dependencies from different roots can reuse an older
# executable if timestamps happen to line up. Isolate both build graphs.
cache=${CARGO_TARGET_DIR:-"$out/target"}
mkdir -p "$cache/lives44-base-86012594" "$cache/lives44-candidate"
base_target=$(cd "$cache/lives44-base-86012594" && pwd -P)
export CARGO_TARGET_DIR
CARGO_TARGET_DIR=$(cd "$cache/lives44-candidate" && pwd -P)
test "$base_target" != "$CARGO_TARGET_DIR"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_RELEASE_LTO=false
export CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
export AIWORLD_IDENTITY=off
unset AIWORLD_EVENINGS
cargo44() {
    cargo --config 'profile.release.package.aiworld-core.opt-level=0' \
      --config 'profile.release.package.aiworld-core.codegen-units=256' \
      run --release --locked -p aiworld-core --example "$@"
}
(cd "$out/base"; export CARGO_TARGET_DIR="$base_target"; cargo44 lives44_census -- "$offset") > "$out/a.jsonl"
cargo44 lives44_census -- "$offset" > "$out/c.jsonl"
for k in a c; do python3 "$lab/census.py" < "$out/$k.jsonl" > "$out/$k.json"; done
python3 - "$out/a.json" "$out/c.json" <<'PYEOF'
import json, sys
from pathlib import Path
a, c = (json.loads(Path(f).read_text(encoding="utf8")) for f in sys.argv[1:])
if a == c or len(a["missing"]) != 10:
    raise SystemExit("Unexpected control: verify the source tree and Cargo target directories")
PYEOF
cargo44 lives44_pairs -- "$offset" > "$out/pairs.jsonl"
python3 "$lab/pairs.py" < "$out/pairs.jsonl" > "$out/pairs.json"
cargo44 lives44_pairs -- "$offset" > "$out/repeat.jsonl"
python3 "$lab/evidence.py" "$out/pairs.jsonl" "$out/repeat.jsonl" > "$out/pairs.csv"
cargo44 lives44_pairs -- --observe > "$out/observations.jsonl"
cargo44 lives44_pairs -- --demo "$out/demo.db"
echo "Synthetic results and demo: $out"
