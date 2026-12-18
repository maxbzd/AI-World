#!/bin/sh
# Run the old acceptance tests as written against this candidate; stage only
# fixed upstream test code. Only disposable loopback listeners; no external compute or user profile.
set -eu
exe=$(realpath "${1:?path to built candidate AIWorld}"); seed=${2:-241061}
root=$(git rev-parse --show-toplevel); stage=$(mktemp -d); trap 'rm -rf "$stage"' EXIT
export PYTHONDONTWRITEBYTECODE=1 CHROMIUM=${CHROMIUM:-$(command -v chromium)}; export CHROME="$CHROMIUM"
world=067411e0072087d9456662ba3dcb443602671e4d
money=eaa11d08dfc8d720d1219d7a4319d592c604e6a3
joint=546fbfba2aa74ace4287e62b346befdcb820840a
for input in "$world:195-world" "$money:196-money" "$joint:201-world-money"; do
  rev=${input%%:*}; name=${input#*:}
  git -C "$root" cat-file -e "$rev^{commit}" || { echo "Fetch pinned input $rev first." >&2;exit 2; }
  git -C "$root" archive "$rev" "lab/internet-2027/$name" > "$stage/fixture.tar"
  tar -xf "$stage/fixture.tar" -C "$stage"
done
for dir in data app viewer providers.toml; do ln -s "$root/$dir" "$stage/$dir"; done
cd "$stage"
python3 -B lab/internet-2027/201-world-money/joint_ui.py --bin "$exe" --seed "$seed" --width 390 1440
python3 -B lab/internet-2027/201-world-money/receipt_ui.py "$exe" "$seed"
python3 -B lab/internet-2027/201-world-money/reopen_ui.py "$exe" "$seed"
python3 -B lab/internet-2027/195-world/check.py --root "$root" --bin "$exe" --seed "$seed" --width 390 1440
