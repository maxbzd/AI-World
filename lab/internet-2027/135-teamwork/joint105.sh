#!/bin/sh
# Usage from the #135 checkout: sh lab/internet-2027/135-teamwork/joint105.sh /new/path
# Fetch #105's exact SHA beforehand. Never writes to a tracked dependency branch.
set -eu
dst=${1:?specify new directory}
test ! -e "$dst"
sha=bf4ae7232d5b95d4fd15c5825f887fa0f31043e6
git worktree add --no-checkout --detach "$dst" "$sha"
git -C "$dst" sparse-checkout set core app server data/world/kyiv-2019 data/initiative-needs data/initiative-needs-atlas lab/idea_diversity lab/initiatives lab/internet-2027/105-library lab/world-v6/80-social
git -C "$dst" checkout --detach "$sha"
mkdir -p "$dst/core/src/teamwork"
cp core/src/teamwork/*.rs "$dst/core/src/teamwork/"
printf '\npub mod teamwork;\n' >> "$dst/core/src/lib.rs"
cp lab/internet-2027/135-teamwork/joint105.rs "$dst/core/tests/joint135.rs"
cd "$dst"
cargo test --offline --locked -p aiworld-core --test joint135 -- --test-threads=1
