#!/bin/sh
# From a clean #96 checkout; prepare isolated dependency checkouts only.
# No fetch, no merges or writes to the originating tree, no cleanup.
set -eu
if [ "$#" != 1 ] || [ -e "$1" ]; then
    echo "Usage: sh .../join.sh NEW_DIRECTORY" >&2
    exit 2
fi
root=$(git rev-parse --show-toplevel)
cd "$root"
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
accounts=34e80b0d2b83758c0cc26cd01c91ae3189a4a01c
reactions=ad62ae960c34c20e607cafd3993a06da5a374e14
bounds=a2cc4943e7a79b3207d872422760e954a6301959
for commit in "$base" "$accounts" "$reactions" "$bounds"; do
    git cat-file -e "$commit^{commit}"
done
git diff --exit-code --quiet HEAD -- core lab/internet-2027/96-policy
mkdir "$1"
T=$(cd "$1" && pwd)
# #89's own pinned recipe prepares #81 with the #83 and #89 connectors.
git clone --no-checkout --shared "$root" "$T/boundaries"
(
    cd "$T/boundaries"
    git sparse-checkout init --cone
    git sparse-checkout set core/src/social/boundaries lab/world-v7-social/89-boundaries
    git checkout --detach "$bounds"
    sh lab/world-v7-social/89-boundaries/connect.sh "$T/game"
)
git diff "$base" HEAD -- core/src/lib.rs core/src/store.rs > "$T/registration.patch"
git -C "$T/game" apply --check "$T/registration.patch"
git -C "$T/game" apply "$T/registration.patch"
git archive HEAD core/src/policy core/tests/policy96.rs | tar -x -C "$T/game"
printf '\npub mod boundaries;\n' >> "$T/game/core/src/policy/mod.rs"
cp lab/internet-2027/96-policy/policy96_joint.rs "$T/game/core/examples/"
git -C "$T/game" diff --check
echo "Joint working tree: $T/game"
