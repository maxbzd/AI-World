#!/usr/bin/env bash
# Run from a DISPOSABLE full clone with Git >=2.51, Python 3.10+ and Rust edition 2024.
# Creates detached worktrees only. Does not push, merge published branches, or touch game saves.
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
R="$(git rev-parse --show-toplevel)"
O="$(realpath -m "${1:?supply new destination directory}")"
test ! -e "$O"; mkdir -p "$O/bin"
base="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["base"])' "$D/manifest.json")"
git fetch --no-tags origin "$base"
git worktree add --detach "$O/base" "$base"
while read -r n pr sha; do
  git fetch --no-tags origin "refs/pull/$pr/head"
  test "$(git rev-parse FETCH_HEAD)" = "$sha" || { echo "PR changed; explicitly fetch $sha for this old manifest" >&2; exit 2; }
  git worktree add --detach "$O/p$n" "$sha"
done < <(python3 -c 'import json,sys;[print(d["n"],d["pr"],d["sha"]) for d in json.load(open(sys.argv[1]))["dependencies"]]' "$D/manifest.json")
python3 -B "$D/compose.py" "$R" --checkout "$O/full-conflicts" >"$O/composition.json"
cmp "$O/composition.json" "$D/composition.json"
python3 -B "$D/pair.py" "$R" "$O/pair" >"$O/pair.json"
export CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=1 CARGO_PROFILE_DEV_DEBUG=0
build() { (cd "$O/$1"; CARGO_TARGET_DIR="$O/target-$1" cargo build --locked -p aiworld-core "${@:2}"); }
cp "$O/p125/lab/internet-2027/125-cinema/driver.rs" "$O/base/core/examples/cinema125driver.rs"
cp "$O/p125/lab/internet-2027/125-cinema/driver.rs" "$O/p125/core/examples/cinema125driver.rs"
build base --bin aiworld --example cinema125driver
build p125 --bin aiworld-cinema --example cinema125driver
build p124 --bin aiworld
build p127 --bin aiworld-artists
build pair --bin aiworld --bin aiworld-artists
cp "$O/target-base/debug/aiworld" "$O/bin/stock"
cp "$O/target-base/debug/examples/cinema125driver" "$O/bin/cinema-base-driver"
cp "$O/target-p125/debug/examples/cinema125driver" "$O/bin/cinema-driver"
cp "$O/target-p125/debug/aiworld-cinema" "$O/bin/cinema"
cp "$O/target-p124/debug/aiworld" "$O/bin/music"
cp "$O/target-p127/debug/aiworld-artists" "$O/bin/artists"
cp "$O/target-pair/debug/aiworld" "$O/bin/pair-world"
cp "$O/target-pair/debug/aiworld-artists" "$O/bin/pair-artists"
sha256sum "$O"/bin/* > "$O/binaries.sha256"
