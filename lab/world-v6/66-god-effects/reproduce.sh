#!/usr/bin/env bash
# Run from any directory in a clean checkout. Never accepts a player save.
set -euo pipefail
cd "$(dirname "$0")/../../.."
lab=lab/world-v6/66-god-effects
export AIWORLD_MIND=mock AIWORLD_IDENTITY=off
unset AIWORLD_LLM_LOG GOD66_SEED
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-1}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/target}"
log=$(mktemp -d "${TMPDIR:-/tmp}/aiworld66.XXXXXXXX")
echo "Evidence: $log"
node --input-type=module --check < viewer/app/ui/god.js
node --input-type=module --check < viewer/app/ui/god-history.js
git diff --check 0043d226f71455bd6cbc5f6815d5476aea0ea568..HEAD
cargo build --locked --bin aiworld --bin aiworld-server --bin AIWorld
cargo test --locked -p aiworld-server --lib -- --test-threads=1
cargo test --locked -p aiworld-core --test god_editor --test personal -- --test-threads=1
engine=(
    a_world_refuses_to_run_on_changed_data
    rankings_dossiers_and_god_mode_work_and_replay
    memory_lookup_is_private_bounded_routed_and_replayable
    replay_miss_fails_cleanly_and_leaves_the_world_untouched
    replay_from_recorded_calls_needs_no_model
    stop_and_resume_equals_one_long_run
    fork_continues_identically_unless_reseeded
    same_district_name_does_not_allow_a_conversation_across_cities
    agenda_survives_reopen_and_wakes_once_per_deadline
    agenda_checkin_reaches_only_the_contact_and_never_transfers_cash
)
cargo test --locked -p aiworld-core --test engine -- --test-threads=1 --exact "${engine[@]}"
cargo test --locked -p aiworld-core --test god_effects -- --test-threads=1 --nocapture | tee "$log/4301.log"
for seed in 66017 66029; do
    GOD66_SEED=$seed cargo test --locked -p aiworld-core --test god_effects seven_triples -- --test-threads=1 --nocapture | tee "$log/$seed.log"
done
python3 "$lab/check.py" "$log/4301.log" "$log/66017.log" "$log/66029.log" --out "$log/trace.jsonl"
cmp "$lab/trace.jsonl" "$log/trace.jsonl"
: "${CHROMIUM:?For UI tests set CHROMIUM to a local Chromium binary and install Python Playwright}"
bin="$CARGO_TARGET_DIR/debug"
python3 "$lab/browser.py" --bin "$bin" --screens "$log/screens"
python3 "$lab/browser.py" --bin "$bin" --seed 66017 --screens "$log/screens66017"
python3 scripts/smoke_god_editor.py --bin "$bin" --seed 4301
python3 scripts/smoke_god_editor.py --bin "$bin" --seed 4319
python3 scripts/smoke_god_group.py --bin "$bin" --residents 150
python3 "$lab/desktop.py" --app "$bin/AIWorld"
python3 scripts/smoke_god_desktop.py --app "$bin/AIWorld"
git status --short
