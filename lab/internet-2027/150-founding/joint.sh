#!/bin/sh
# Run from a clean #150 checkout with pins fetched; pass a NEW scratch path.
# No dependency branch is merged. Replace symlinks and existing targets are forbidden.
set -eu
dst=${1:?new directory required}
test ! -e "$dst"
src=$(git rev-parse --show-toplevel);cd "$src"
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
v85=3d914c850b975f9204550f41f2304071871f098b
v137=b505636ff6d8cae2c7eaa86e7c75e9bc95cc9b22
mine=$(git rev-parse HEAD);git merge-base --is-ancestor "$base" "$mine"
mkdir -p "$dst";dst=$(cd "$dst" && pwd)
git archive "$base" Cargo.toml Cargo.lock core server app/Cargo.toml app/src/main.rs data/initiative-needs data/initiative-needs-atlas lab/idea_diversity lab/initiatives lab/study-v1.json lab/fixtures.json lab/world_sketch lab/fork_lab data/world/kyiv-2019 data/world/cities data/world/migration.toml data/world/start_cities.toml providers.toml | tar -x -C "$dst"
git archive "$v85" core/src/founders lab/world-v7-social/85-founders | tar -x -C "$dst"
git archive "$v137" core/src/software | tar -x -C "$dst"
git archive "$mine" core/src/founding lab/internet-2027/150-founding | tar -x -C "$dst"
git diff "$base" "$v137" -- core/src/lib.rs core/src/main.rs >"$dst/wire137.patch"
git diff "$base" "$mine" -- core/src/lib.rs core/src/main.rs core/src/sim.rs core/src/store.rs server/src/events_db.rs >"$dst/wire150.patch"
cd "$dst";git init -q
sh lab/world-v7-social/85-founders/connect.sh
git apply -C1 wire137.patch;git apply -C1 --exclude=server/src/events_db.rs wire150.patch
# Both branches add a redactor at the start of the same function. Preserve
# both complete bodies and verify the shared preimage rather than picking a side.
git -C "$src" show "$mine:server/src/events_db.rs" >events150.rs
git -C "$src" show "$base:server/src/events_db.rs" >events-base.rs
python3 - <<'PYRED'
from pathlib import Path
p=Path("server/src/events_db.rs")
base=Path("events-base.rs").read_text()
a=p.read_text()
b=Path("events150.rs").read_text()
anchor='    fn redact(record: &mut Value) {'
assert a.count(anchor)==b.count(anchor)==base.count(anchor)==1
start='fn public_effects(payload: &mut Value) {\n'
extra=a.split(start,1)[1].split(anchor,1)[0]
assert extra and a.replace(extra,'',1)==base and 'product85' in extra
p.write_text(b.replace(anchor,extra+anchor,1))
PYRED
printf 'base=%s\n85=%s\n137=%s\n150=%s\n' "$base" "$v85" "$v137" "$mine"
# cargo build --locked -p aiworld-core --bin aiworld --example founders85
# python3 lab/internet-2027/150-founding/joint.py --game target/debug/aiworld --founders target/debug/examples/founders85
