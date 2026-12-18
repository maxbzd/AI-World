#!/bin/bash
# Warm variant: reuse the exact already compiled core. No cargo build or compilation of dependencies.
set -eu
src=$1; out=$2; target=$3; lib=$4
[[ -f $lib ]] || exit 2
args=(); for d in "$target"/debug/build/*/*/out; do args+=(-L "dependency=$d" -L "native=$d"); done
flock /tmp/aiworld-run-core-build.lock rustc --edition=2024 -C debuginfo=0 -C codegen-units=1 "$src" --extern "aiworld_core=$lib" "${args[@]}" -o "$out"
