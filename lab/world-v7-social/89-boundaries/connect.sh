#!/bin/sh
# From checkout of #89. No fetch, merge, checkout of another PR over yours,
# modification of tracked registration files here, or removal of directories.
set -eu
if [ "$#" -ne 1 ] || [ -e "$1" ]; then
    echo "Usage: sh .../connect.sh /new/path/for/temporary/checkout" >&2
    exit 2
fi
root=$(git rev-parse --show-toplevel)
lab="$root/lab/world-v7-social/89-boundaries"
accounts=34e80b0d2b83758c0cc26cd01c91ae3189a4a01c
reactions=ad62ae960c34c20e607cafd3993a06da5a374e14
git cat-file -e "$accounts^{commit}"
git cat-file -e "$reactions^{commit}"
git worktree add --detach --no-checkout "$1" "$accounts"
cd "$1"
git sparse-checkout init --cone
git sparse-checkout set core server app/src lab/idea_diversity lab/initiatives \
  lab/world-v6/80-social lab/world-v7-social/81-core data/initiative-needs \
  data/initiative-needs-atlas data/taxonomy data/world/cities data/world/kyiv-2019
git read-tree -mu HEAD
git show "$reactions:lab/world-v7-social/83-reactions/connect.patch" | git apply -
mkdir -p core/src/social/reactions
for f in mod.rs bridge.rs view.rs; do
    git show "$reactions:core/src/social/reactions/$f" > "core/src/social/reactions/$f"
done
git show "$reactions:lab/world-v7-social/83-reactions/social83.rs" > core/examples/social83.rs
git apply --check "$lab/connect.patch"
git apply "$lab/connect.patch"
cp -R "$root/core/src/social/boundaries" core/src/social/
cp "$lab/social89.rs" core/examples/
git diff --check
