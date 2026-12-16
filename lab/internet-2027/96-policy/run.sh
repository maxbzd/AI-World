#!/bin/sh
# Re-run this from a clean checkout; OUTPUT may not already exist.
set -eu
if [ "$#" != 2 ] || [ -e "$1" ]; then
    echo "Usage: sh .../run.sh NEW_OUTPUT pilot|holdout" >&2
    exit 2
fi
case "$2" in
    pilot) set -- "$1";;
    holdout) set -- "$1" --holdout;;
    *) exit 2;;
esac
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
lab=lab/internet-2027/96-policy
mkdir "$1"
T=$(cd "$1" && pwd)
shift
cd "$(git rev-parse --show-toplevel)"
test -z "$(git status --porcelain -- core $lab)"
unset AIWORLD_SOCIAL
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
mkdir "$T/original"
git archive "$base" Cargo.toml Cargo.lock core server app/Cargo.toml app/build.rs app/src \
    lab/idea_diversity lab/initiatives lab/study-v1.json lab/fixtures.json lab/world-v6/80-social \
    data/initiative-needs data/initiative-needs-atlas data/taxonomy data/world/cities data/world/kyiv-2019 \
    > "$T/original.tar"
tar -xf "$T/original.tar" -C "$T/original"
sh "$lab/join.sh" "$T/join"
(
    cd "$T/original"
    cargo build --locked --target-dir "$T/b0" -p aiworld-core --example social80
)
cargo test --locked --target-dir "$T/b1" -p aiworld-core --lib --test policy96 -- --test-threads=1
cargo build --locked --target-dir "$T/b1" -p aiworld-core --example policy96
(
    cd "$T/join/game"
    cargo test --locked --target-dir "$T/b2" -p aiworld-core --test policy96
    cargo build --locked --target-dir "$T/b2" -p aiworld-core --example policy96_joint
)
python3 -B "$lab/verify.py" --stock "$T/b0/debug/examples/social80" \
    --policy "$T/b1/debug/examples/policy96" --joint "$T/b2/debug/examples/policy96_joint" \
    --out "$T/measure" "$@" >"$T/result.jsonl"
cat "$T/result.jsonl"
