#!/bin/sh
# Disposable integration checkout. No fetch, edits or merge in the source tree.
set -eu
if [ "$#" != 1 ] || [ -e "$1" ]; then echo "join.sh NEW_DIRECTORY" >&2; exit 2; fi
root=$(git rev-parse --show-toplevel)
cd "$root"
lab=lab/internet-2027/118-communities
a=34e80b0d2b83758c0cc26cd01c91ae3189a4a01c
r=ad62ae960c34c20e607cafd3993a06da5a374e14
f=556107e7084f6d724e47879422b252af8f212c35
b=a2cc4943e7a79b3207d872422760e954a6301959
for h in "$a" "$r" "$f" "$b"; do git cat-file -e "$h^{commit}"; done
git diff --exit-code --quiet HEAD -- core
mkdir "$1"
target=$(cd "$1" && pwd)
# A shallow clone can omit pinned commits that are reachable only through
# an alternate or FETCH_HEAD. Read these objects in place in a fresh index.
git init -q "$target/bounds"
{
    LC_ALL=C git count-objects -v | sed -n 's/^alternate: //p' | awk '{a[NR]=$0} END {for(i=NR;i>0;i--) print a[i]}'
    git rev-parse --path-format=absolute --git-path objects
} > "$target/bounds/.git/objects/info/alternates"
(
    cd "$target/bounds"
    git sparse-checkout init --cone
    git sparse-checkout set core/src/social/boundaries lab/world-v7-social/89-boundaries
    git checkout -q --detach "$b"
    sh lab/world-v7-social/89-boundaries/connect.sh "$target/game"
)
git archive "$f" viewer/app/formats | tar -x -C "$target"
git archive HEAD core/src/communities | tar -x -C "$target/game"
python3 "$lab/connect.py" "$target/game"
cp "$lab/joint.rs" "$target/game/core/examples/joint118.rs"
cp "$lab/format.mjs" "$target/format.mjs"
git -C "$target/game" diff --check
echo "$target/game"
