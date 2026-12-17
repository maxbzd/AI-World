#!/bin/sh
# Use a new temporary path and a fresh Cargo target; never combine PRs here.
set -eu
L=lab/internet-2027/138-assistant
P64=b5bcff4e33c000a1de93ee5be69f1243751030f4
P96=cecf59ed282840a0f1580a3e5c0981c8fc394854
T=$(mktemp -d)
echo "Temporary tree: $T"
mkdir "$T/joint"
cp -r core Cargo.toml Cargo.lock "$T/joint/"
for d in app server data lab; do ln -s "$PWD/$d" "$T/joint/$d"; done
for file in core/src/policy/mod.rs core/src/policy/r6.rs core/src/store.rs core/tests/policy96.rs; do
    mkdir -p "$T/joint/$(dirname "$file")"
    git show "$P96:$file" > "$T/joint/$file"
done
printf '\npub mod policy;\n' >> "$T/joint/core/src/lib.rs"
cat "$L/joint96.rs" >> "$T/joint/core/tests/assistant138.rs"
for file in $(git ls-tree -r --name-only "$P64" lab/world-v5/49-mind lab/world-v6/64-decisions | grep '\.py$'); do
    mkdir -p "$T/$(dirname "$file")"
    git show "$P64:$file" > "$T/$file"
done
(cd "$T/lab/world-v6/64-decisions"; python3 -m unittest)
python3 "$L/joint64.py" "$T" "$1"
(cd "$T/joint"; cargo test --locked --target-dir "$T/target" -p aiworld-core --test policy96 --test assistant138 -- --nocapture)
