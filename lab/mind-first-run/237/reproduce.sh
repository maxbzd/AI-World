#!/usr/bin/env bash
# Run from any location in a checkout of the proposed SHA. Only temporary synthetic worlds.
set -euo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
lab="$root/lab/mind-first-run/237"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cd "$root"
# Different checkouts can otherwise share stale crate artifacts; never use another job's target.
target_parent="${CARGO_TARGET_DIR:-$root/target}"
case "${1:-candidate}" in
  candidate)
    key=$(cat core/src/judge.rs core/src/sim.rs core/tests/living_actor.rs | sha256sum | cut -c1-16)
    export CARGO_TARGET_DIR="$target_parent/run237-candidate-$key"
    python3 "$lab/verify.py"
    cargo test --locked --offline -p aiworld-core --test living_actor -- --test-threads=1
    cargo test --locked --offline -p aiworld-core --lib sim::living_actor_tests:: -- --test-threads=1
    cargo test --locked --offline -p aiworld-core --test engine agenda_ -- --test-threads=1
    cargo test --locked --offline -p aiworld-core --test engine what_the_dead_owned_goes_to_the_heir -- --exact
    cargo test --locked --offline -p aiworld-core --test scale_replay -- --test-threads=1
    ;;
  baseline)
    base=0c489d9a5208e2b533baa528bb492a052d0966ab
    source=06231b6fcc8d0c6986438640efc27c7810b6beb3
    tmp=$(mktemp -d); trap 'rm -rf -- "$tmp"' EXIT
    export CARGO_TARGET_DIR="$target_parent/run237-baseline-$base"
    git archive "$base" Cargo.toml Cargo.lock core app/Cargo.toml app/src server/Cargo.toml server/src \
      data/world/kyiv-2019 data/world/cities data/world/start_cities.toml data/world/migration.toml \
      data/initiative-needs data/initiative-needs-atlas lab/fixtures.json lab/study-v1.json \
      lab/idea_diversity lab/initiatives/weights.json | tar x -C "$tmp"
    git show "$source:lab/mind-benchmark/216/social216.rs" > "$tmp/core/examples/for237baseline.rs"
    (cd "$tmp" && echo '1a1140da02a2e882a4fd8153759c7c6deb20d5e0bda04971791eec13d147028a  core/examples/for237baseline.rs' | sha256sum -c -)
    mkdir -p "$tmp/lab/mind-first-run/237"
    cp "$lab/legacy_event.json" "$tmp/lab/mind-first-run/237/"
    cp core/tests/living_actor.rs "$tmp/core/tests/"
    cd "$tmp"
    cargo run --locked --offline -p aiworld-core --example for237baseline -- data/world/kyiv-2019 "$tmp/world.sqlite" life > "$tmp/216.json"
    python3 - "$tmp" <<'PY'
import json, pathlib, sqlite3, sys
d = pathlib.Path(sys.argv[1])
o = json.loads((d/'216.json').read_text())
a, = o['actions']
assert o['reopened'] and a['ok'] and a['minutes'] == 3 and a['effect_count'] == 5
assert not o['after']['actors'][0]['alive']
assert o['after']['actors'][1]['inbox'] == [{'at': 0,'from': 1,'text':'bench216 synthetic boundary'}]
with sqlite3.connect('file:' + str(d/'world.sqlite') + '?mode=ro', uri=True) as c:
    seq,payload = c.execute("select seq,payload from events where kind='action_resolved'").fetchone()
assert seq == 13 and json.loads(payload) == json.loads((d/'lab/mind-first-run/237/legacy_event.json').read_text())
print('original 216/08.4: synthetic accepted message, seq 13, 3 minutes, 5 effects, reproduced')
PY
    rc=0
    cargo test --locked --offline -p aiworld-core --test living_actor -- --test-threads=1 > "$tmp/red.log" 2>&1 || rc=$?
    [[ $rc == 101 ]] || { cat "$tmp/red.log"; exit 1; }
    grep -F '3 passed; 4 failed' "$tmp/red.log"
    for s in dead_actor_does_not_move_existing_cash dead_actor_cannot_message_transfer_or_start_a_model_call_even_after_reload \
      unknown_actor_is_an_error_not_a_panic_or_a_dead_recipient judge_rechecks_a_reply_prepared_while_alive_against_current_actor; do
      grep -Fx "test $s ... FAILED" "$tmp/red.log"
    done
    grep -F 'post-death payment accepted:' "$tmp/red.log"
    grep -F 'no entry found for key' "$tmp/red.log"
    ;;
  *) echo 'usage: bash reproduce.sh [candidate|baseline]' >&2; exit 2 ;;
esac
