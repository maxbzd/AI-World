#!/usr/bin/env bash
# Small test harness against the library of the just-built combined Desktop.
# Run from the clean #104 checkout. Pass a dedicated debug Cargo target.
set -eu
target="$(realpath "${1:?pass the clean Cargo target of the combined build}")/debug"
seed="${2:-104902}"
tmp="$(mktemp -d)"
mapfile -t dirs < <(find -L "$target/build" -maxdepth 3 -type d -name out)
if test -d "$target/deps"; then dirs+=("$target/deps"); fi
mapfile -t libs < <(find -L "$target" -type f -name '*.a' -printf '%h\n'|sort -u)
args=()
for d in "${dirs[@]}"; do args+=(-L "dependency=$d"); done
for d in "${libs[@]}"; do args+=(-L "native=$d"); done
for crate in aiworld_core rusqlite serde_json; do
  mapfile -t ext < <(find -L "$target" -type f -name "lib$crate-*.rlib")
  test "${#ext[@]}" = 1
  args+=(--extern "$crate=${ext[0]}")
done
CARGO_MANIFEST_DIR="$PWD/core" rustc --edition 2024 --test \
  --crate-name forms104_linked_tests -C debuginfo=0 "${args[@]}" core/tests/forms104.rs -o "$tmp/forms104"
FORMS_SEED="$seed" "$tmp/forms104" --test-threads=1
