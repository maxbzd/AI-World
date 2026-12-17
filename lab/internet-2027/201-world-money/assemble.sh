#!/usr/bin/env bash
# Isolated copies only. No pushes, merges or changes to the source repository.
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
out=${1:?pass a new or empty directory}; mkdir -p -- "$out"
test -z "$(ls -A "$out")" || { echo "refusing nonempty directory" >&2; exit 2; }
source=${AIWORLD_SOURCE:-https://github.com/maxbzd/AI-World.git}
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
world=067411e0072087d9456662ba3dcb443602671e4d
money=eaa11d08dfc8d720d1219d7a4319d592c604e6a3
if [[ -d $source ]]; then
  source=$(cd "$source" && pwd)
  git clone -q --local --no-checkout -- "$source" "$out"
  cd "$out"
else
  cd "$out"; git init -q
fi
for sha in "$base" "$world" "$money"; do
  if ! git cat-file -e "$sha^{commit}" 2>/dev/null; then
    git fetch -q --depth=1 --no-tags "$source" "$sha"
    test "$(git rev-parse FETCH_HEAD)" = "$sha"
  fi
  test "$(git rev-parse "$sha^{commit}")" = "$sha"
done
git checkout -q --detach "$world"
tmp=$(mktemp -d); trap 'rm -r -- "$tmp"' EXIT
git diff --binary "$base" "$money" > "$tmp/input.patch"
if git apply --3way "$tmp/input.patch"; then echo "missing expected conflict" >&2; exit 1; fi
p=viewer/app/ui/god.js
test "$(git diff --name-only --diff-filter=U)" = "$p"
for n in 1 2 3; do git show ":$n:$p" > "$tmp/g$n"; done
git merge-file --theirs -p "$tmp/g2" "$tmp/g1" "$tmp/g3" > "$p"
git add "$p"
git apply --check --index "$lab/integration.patch"
git apply --index "$lab/integration.patch"
git diff --cached --check
test "$(git write-tree)" = 016cab058ccee1fc65d16e7dd9fb7f54328d9c27
echo "Combined working tree (not a release): $(pwd)"
