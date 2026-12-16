#!/bin/sh
# Build a disposable dependency checkout from pinned objects already fetched.
# No remote writes or branch changes, no edits to the original worktree.
set -eu
test "$#" -eq 1 && test ! -e "$1"
root=$(git rev-parse --show-toplevel)
cd "$root"
lab="$root/lab/internet-2027/122-inbox"
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
boundary=a2cc4943e7a79b3207d872422760e954a6301959
attention=b99ff5819f25509c6d4db66ca18753ff99857859
for c in "$base" "$boundary" "$attention" 34e80b0d2b83758c0cc26cd01c91ae3189a4a01c ad62ae960c34c20e607cafd3993a06da5a374e14; do
    git cat-file -e "$c^{commit}"
done
mkdir "$1"
t=$(cd "$1" && pwd)
git clone -q --shared --no-checkout "$root" "$t/bounds"
(
  cd "$t/bounds"
  git sparse-checkout init --cone
  git sparse-checkout set core/src/social/boundaries lab/world-v7-social/89-boundaries
  git checkout --detach "$boundary"
  sh lab/world-v7-social/89-boundaries/connect.sh "$t/game"
)
# Independent additions from #95. For the four overlapping files,
# registration.patch preserves both validators and both revision updates.
git diff "$base" "$attention" -- core/src >"$t/attention.patch"
cd "$t/game"
git apply --exclude=core/src/events.rs --exclude=core/src/sim.rs \
    --exclude=core/src/world.rs --exclude=core/src/replay.rs "$t/attention.patch"
git apply "$lab/registration.patch"
cp "$root/core/src/inbox.rs" core/src/
printf '\npub mod inbox;\n' >>core/src/lib.rs
mkdir -p core/src/inbox
cp "$root/core/src/inbox/resident.rs" core/src/inbox/resident.rs
printf '\npub mod resident;\n' >>core/src/inbox.rs
cp "$lab/combined.rs" core/examples/inbox122.rs
git diff --check
