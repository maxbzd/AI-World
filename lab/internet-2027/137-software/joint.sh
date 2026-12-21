#!/bin/sh
# From the tested #137 checkout. Pass NEW scratch directory. No merge/push of dependency code.
set -eu
dest=${1:?new directory required}
test ! -e "$dest"
here=$(git rev-parse --show-toplevel)
cd "$here"
sha85=3d914c850b975f9204550f41f2304071871f098b
sha135=6504aba67ad161c1801c7990b761b886961bbf02
git cat-file -e "$sha85^{commit}"
git cat-file -e "$sha135^{commit}"
git worktree add --detach "$dest" HEAD
dest=$(cd "$dest" && pwd)
git archive "$sha85" core/src/founders lab/world-v7-social/85-founders | tar -x -C "$dest"
git archive "$sha135" core/src/teamwork core/src/bin/aiworld-teamwork.rs | tar -x -C "$dest"
cd "$dest"
sh lab/world-v7-social/85-founders/connect.sh
printf '\npub mod teamwork;\n' >> core/src/lib.rs
cargo build --locked -p aiworld-core --bin aiworld --bin aiworld-teamwork --example founders85
python3 lab/internet-2027/137-software/joint.py "${CARGO_TARGET_DIR:-target}/debug"
