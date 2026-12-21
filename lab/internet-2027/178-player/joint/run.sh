#!/usr/bin/env bash
# Pairwise only, never merge or push. Run from a clean maxbzd/AI-World checkout.
# Requires the three pinned commits in the local object store; to obtain one:
# git fetch --filter=blob:none --depth=1 origin <SHA>. Keep a common heavyweight lock if sharing a host.
set -euo pipefail
root=$(git rev-parse --show-toplevel)
src=$(git -C "$root" rev-parse HEAD); base=5f3e190d7498f94ad6a0635a7e2181822f46b224
: "${JOINT_ROOT:?Choose a new writable directory for temporary pair source trees and logs}"
mkdir -p "$JOINT_ROOT";here=$(cd "$(dirname "$0")" && pwd)
runcargo(){ if test -n "${HEAVY_LOCK:-}"; then flock "$HEAVY_LOCK" cargo "$@"; else cargo "$@"; fi; }
for pair in ${PAIRS:-96 101 142}; do
 case "$pair" in 96) pin=cecf59ed282840a0f1580a3e5c0981c8fc394854; file=policy96;;101) pin=c489569cae0e1bef38f7efb83c16c2e2f7454a9e;file=browser101;;142) pin=621075a75045b7c4e18a3e5f7737c296ef1c34c4;file=payments142;;*) exit 2;;esac
 dest="$JOINT_ROOT/pair-$pair";test ! -e "$dest";git -C "$root" cat-file -e "$pin^{commit}"
 # Copy checked-out code only. Compatible data are shared read-only. No dependency enters the author's branch.
 mkdir "$dest";cp -a "$root/core" "$root/server" "$dest/";cp "$root/Cargo.toml" "$root/Cargo.lock" "$dest/"
 mkdir -p "$dest/viewer";cp -a "$root/viewer/app" "$dest/viewer/"
 cp -a "$root/app" "$dest/app";ln -s "$root/data" "$dest/data";ln -s "$root/lab" "$dest/lab"
 git -C "$root" diff "$base" "$pin" -- core server viewer/app > "$dest/source.patch"
 (cd "$dest" && git apply --check source.patch && git apply source.patch)
 if test "$pair" = 101;then
   cat "$here/$file.rs" >> "$dest/server/src/browser/mod.rs"
   (cd "$dest" && runcargo test --offline --locked -p aiworld-server --lib player178_joint -- --nocapture) 2>&1 | tee "$JOINT_ROOT/pair-$pair.log"
 else
   cp "$here/$file.rs" "$dest/core/tests/pair178.rs"
   (cd "$dest" && runcargo test --offline --locked -p aiworld-core --test pair178 -- --nocapture) 2>&1 | tee "$JOINT_ROOT/pair-$pair.log"
 fi
 grep -q 'test result: ok. 1 passed' "$JOINT_ROOT/pair-$pair.log"
 printf 'PASS %s %s %s\n' "$pair" "$src" "$pin"
done
