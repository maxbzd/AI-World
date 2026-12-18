#!/usr/bin/env bash
# Cold build from already available public source Git objects. No network or user saves.
# ARG1: repo containing the listed SHA objects; ARG2: directory that does not yet exist.
set -euo pipefail
repo=$(cd "${1:?input Git repo}" && pwd); mkdir "${2:?new working directory}"; w=$(cd "$2" && pwd)
me=$(cd "$(dirname "$0")" && pwd)
base=0c489d9a5208e2b533baa528bb492a052d0966ab; fix=40c128c9f56b36f2f0b097295c4b86c3638c445a
helper=2fe314955f0405b5f81cbdafad201d9d32138780
declare -a trees
export CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 PYTHONDONTWRITEBYTECODE=1
for mode in base src; do
  sha=$fix; flags=(); if [[ $mode = base ]]; then sha=$base; flags=(--base); fi
  root="$w/tree-$mode"; git -C "$repo" worktree add --detach "$root" "$sha"
  [[ $(git -C "$root" rev-parse HEAD) = "$sha" ]]
  if [[ $mode = src ]];then [[ $(git -C "$root" rev-parse 'HEAD^{tree}') = 1fd28ce5afa18c517e00271fdb395c5fe5ab79cd ]];fi
  git -C "$repo" show "$helper:lab/mind-benchmark/218/probe.rs" > "$root/core/examples/probe247.rs"
  cp "$me/dividend.rs" "$root/core/examples/dividend247.rs"
  export CARGO_TARGET_DIR="$w/target-$mode"; d="$CARGO_TARGET_DIR/debug"
  (cd "$root" && flock /tmp/aiworld-run-core-build.lock cargo build --locked --offline -j1 -p aiworld-core --bin aiworld --example probe247 --example dividend247 &&
    flock /tmp/aiworld-run-core-build.lock cargo build --locked --offline -j1 -p aiworld-app --bin AIWorld)
  python3 -B "$me/audit.py" --root "$root" --exe "$d/AIWorld" --game "$d/aiworld" --probe "$d/examples/probe247" "${flags[@]}" > "$w/audit-$mode.json"
  "$d/examples/dividend247" "$root/data/world/kyiv-2019" > "$w/dividend-$mode.csv"
  git -C "$repo" show 280545b96b44ccacdd4d0ec5cb680f0da2eba48e:lab/mind-first-run/241/check.py > "$w/check241.py"
  ui=(); if [[ $mode = base ]]; then ui=(--baseline); fi
  (cd "$root" && python3 -B "$w/check241.py" --root "$root" --bin "$d/AIWorld" --seed 247119 "${ui[@]}") > "$w/ui-$mode.json"
done
python3 -B "$me/extra.py" "$repo" "$w/dividend-base.csv" "$w/dividend-src.csv" > "$w/extra.json"
