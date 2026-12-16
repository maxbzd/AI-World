#!/bin/sh
# Compose only modules in a fresh temporary tree, never merge branches.
set -eu
test "$#" = 1 && test ! -e "$1"
cd "$(git rev-parse --show-toplevel)"
R=ad62ae960c34c20e607cafd3993a06da5a374e14
P=cecf59ed282840a0f1580a3e5c0981c8fc394854
D=lab/internet-2027/119-forums
git diff --quiet HEAD -- core "$D"
git cat-file -e "$R^{commit}"
git cat-file -e "$P^{commit}"
mkdir "$1"
T=$(cd "$1" && pwd)
git archive HEAD Cargo.toml Cargo.lock .cargo core server app/Cargo.toml app/src lab/world-v6/80-social lab/idea_diversity/refinements.txt lab/idea_diversity/methods.txt lab/idea_diversity/local.txt lab/initiatives/weights.json lab/study-v1.json lab/fixtures.json data/taxonomy data/initiative-needs data/initiative-needs-atlas data/world/kyiv-2019 data/world/cities data/world/migration.toml data/world/start_cities.toml | tar -C "$T" -xf -
git archive "$R" core/src/social/reactions | tar -C "$T" -xf -
git archive "$P" core/src/policy | tar -C "$T" -xf -
printf '\npub mod reactions;\n' >> "$T/core/src/social.rs"
printf '\npub mod policy;\n' >> "$T/core/src/lib.rs"
# Only the actual #96 Store helper is needed by its R6 adapter.
git show "$P:core/src/store.rs" > "$T/store96.source"
python3 - "$T" <<'PY'
from pathlib import Path
import sys
d = Path(sys.argv[1])
source = (d/"store96.source").read_text()
marker = "    pub fn event_counts"
helper = source[source.index("    pub(crate) fn policy96_current"):source.index(marker)]
target = d/"core/src/store.rs"
assert helper and target.read_text().count(marker) == 1
target.write_text(target.read_text().replace(marker, helper+marker))
PY
cp "$D/joint.rs" "$T/core/tests/joint119.rs"
cd "$T"
cargo test --locked -p aiworld-core --test joint119 --test forums119 -- --test-threads=1
