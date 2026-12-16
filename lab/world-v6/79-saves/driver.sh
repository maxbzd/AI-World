#!/usr/bin/env bash
# Link against the exact #44 artifacts built for the test. Do not edit its Cargo workspace.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
lives=${1:?checkout of PR 40}
target=${2:?its fresh debug artifact directory, e.g. /tmp/build/target/debug}
out=${3:?new executable path}
export WRITER_SHA
WRITER_SHA=$(git -C "$lives" rev-parse HEAD)
[[ "$WRITER_SHA" == 0fa13f31caf0718bbce20ee7916ca72a648cbe9b ]]
git -C "$lives" diff --quiet HEAD -- core Cargo.lock Cargo.toml
[[ -f "$target/libaiworld_core.rlib" && ! -e "$out" ]]
# Cargo can use debug/deps or per-unit debug/build/.../out directories.
paths=()
while IFS= read -r -d '' path; do
  paths+=(-L "dependency=$path")
done < <(find "$target" -type d \( -name deps -o -name out \) -print0)
rustc --edition=2024 "$here/resume.rs" "${paths[@]}" \
  --extern "aiworld_core=$target/libaiworld_core.rlib" -o "$out"
