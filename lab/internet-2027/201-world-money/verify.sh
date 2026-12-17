#!/usr/bin/env bash
# From the PR checkout: bash lab/internet-2027/201-world-money/verify.sh /new/path new_integer_seed
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
dest=${1:?new empty destination required}
seed=${2:?supply an independent integer seed}; [[ $seed =~ ^[0-9]{1,9}$ ]]
bash "$lab/assemble.sh" "$dest"; cd "$dest"
export CHROMIUM=${CHROMIUM:-$(command -v chromium)} CHROME=${CHROME:-${CHROMIUM:-$(command -v chromium)}}
export CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 CARGO_PROFILE_DEV_DEBUG=0 PYTHONDONTWRITEBYTECODE=1
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-"$PWD/target"}
cargo build --locked -p aiworld-app; bin="$CARGO_TARGET_DIR/debug/AIWorld"
python3 "$lab/joint_ui.py" --bin "$bin" --seed "$seed" --red
python3 "$lab/joint_ui.py" --bin "$bin" --seed "$seed"
python3 "$lab/receipt_ui.py" "$bin" "$seed"
python3 "$lab/reopen_ui.py" "$bin" "$seed"
python3 lab/internet-2027/196-money/browser.py "$bin" "$seed"
python3 lab/internet-2027/195-world/check.py --bin "$bin" --seed "$seed" --width 390 1440
