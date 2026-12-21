#!/bin/sh
# Offline if pinned objects and Cargo cache exist. New paths only.
set -eu
out=${1:?supply a fresh absolute directory}
case "$out" in /*);;*)exit 2;;esac
test ! -e "$out"; mkdir "$out"
root=$(git rev-parse --show-toplevel); L="$root/lab/internet-2027/161-connections"
cd "$root"; v76=e8dfdfed41d5603c9e895a916d6870dba03bb29a; v96=cecf59ed282840a0f1580a3e5c0981c8fc394854
for n in source76 combined;do mkdir "$out/$n";done
# Sparse archived workspaces keep all Cargo paths, without allocating two
# complete copies of unrelated release media. Packs remain read-only.
for n in source76 combined; do
 ref=HEAD;[ "$n" != source76 ] || ref=$v76
 git archive "$ref" Cargo.toml Cargo.lock app core server | tar -x -C "$out/$n"
 ln -s "$root/data" "$out/$n/data"
 ln -s "$root/lab" "$out/$n/lab"
done
mkdir -p "$out/source76/core/examples" "$out/combined/core/examples"
cp "$L/make76.rs" "$out/source76/core/examples/make161fixture.rs"
git archive "$v96" core/src/policy | tar -x -C "$out/combined"
printf '\npub mod policy;\n' >> "$out/combined/core/src/lib.rs"
git show "$v96:core/src/store.rs" | sed -n '/    pub(crate) fn policy96_current(/,/^    }/p' > "$out/store-method"
test -s "$out/store-method"; { printf '\nimpl Store {\n';cat "$out/store-method";printf '\n}\n'; } >> "$out/combined/core/src/store.rs"
cp "$L/policy96.rs" "$out/combined/core/examples/consent161joint.rs"
(cd "$out/source76" && cargo run --locked --target-dir "$out/target76" -p aiworld-core --example make161fixture -- "$out/actual76.db")
(cd "$out/combined" && cargo run --locked --target-dir "$out/target96" -p aiworld-core --example consent161joint -- "$out/actual76.db")
