#!/usr/bin/env bash
# From a clean checkout of this PR, with the three referenced commits available.
# Everything mutable goes in a fresh directory; no branch or automatic cleanup.
set -euo pipefail
root=$(git rev-parse --show-toplevel)
cd "$root"
lab=lab/internet-2027/113-discovery
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
editor=61f5480875d8277557e97908ad7357605945e9bb
index=c2e19bf752a52200379b87626b0de2ed3134493a
test -z "$(git status --porcelain)"
for sha in "$base" "$editor" "$index"; do git cat-file -e "$sha^{commit}"; done
tmp=$(mktemp -d "${TMPDIR:-/tmp}/discovery113.XXXXXXXX")
echo "Disposable location: $tmp" >&2
mkdir "$tmp/saves"
export TMPDIR="$tmp/saves" AIWORLD_SOCIAL=OFF
export CARGO_TARGET_DIR="$tmp/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
checkout() {
  git worktree add --quiet --detach --no-checkout "$tmp/$1" "$2"
  (
    cd "$tmp/$1"
    git sparse-checkout set --no-cone --stdin < "$root/$lab/paths.txt"
    git read-tree -mu HEAD
    test -z "$(git status --porcelain)"
  )
}
checkout base "$base"
checkout joint HEAD
echo "base=$base editor=$editor index=$index code=$(git rev-parse HEAD)" >&2
(
  cd "$tmp/base"
  cargo build --locked -p aiworld-core --example social80 >&2
  cp "$CARGO_TARGET_DIR/debug/examples/social80" "$tmp/stock"
)
# Keep only third-party dependencies between the three linked trees.
cargo clean -p aiworld-core >&2
cargo test --locked -p aiworld-core --lib --test web113 --test discovery >&2
cargo build --locked -p aiworld-core --example social80 --example verify113 >&2
cp "$CARGO_TARGET_DIR/debug/examples/social80" "$tmp/main"
cp "$CARGO_TARGET_DIR/debug/examples/verify113" "$tmp/verify"
cargo clean -p aiworld-core >&2
(
  cd "$tmp/joint"
  for sha in "$editor" "$index"; do
    git diff --binary "$base" "$sha" -- core/src | git apply -
  done
  mkdir core/examples/joint113
  cp "$lab/bridge.rs" core/examples/joint113/
  sed 's|^mod bridge;|#[path = "joint113/bridge.rs"] mod bridge;|' \
    "$lab/joint.rs" > core/examples/joint113.rs
  cargo build --locked -p aiworld-core --example joint113 >&2
  cp "$CARGO_TARGET_DIR/debug/examples/joint113" "$tmp/jointbin"
)
python3 "$lab/measure.py" --stock "$tmp/stock" --main "$tmp/main" \
  --verify "$tmp/verify" --joint "$tmp/jointbin" "$@"
echo "Base and temporary joint worktree retained for inspection under $tmp" >&2
