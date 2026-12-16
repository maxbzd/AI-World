#!/usr/bin/env bash
# From repository root. Refuse to overwrite any old binary, profile or measurement.
set -euo pipefail
dst=${1:?supply a new output directory}
mkdir -- "$dst"
dst=$(cd "$dst" && pwd)
export CARGO_TARGET_DIR="$dst/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_DEV_DEBUG=0 AIWORLD_PREVIEW=1
rustc -Vv > "$dst/toolchain.txt"
cargo -V >> "$dst/toolchain.txt"
function build() {
    local dir="$dst/$1" sha="$2"
    git rev-parse --verify "$sha^{commit}"
    mkdir "$dir"
    git archive "$sha" Cargo.toml Cargo.lock .cargo core server app providers.toml \
        data/world/kyiv-2019 data/world/{migration,start_cities}.toml data/initiative-needs data/initiative-needs-atlas \
        lab/fork_lab lab/initiatives/weights.json lab/idea_diversity lab/study-v1.json lab/fixtures.json \
        viewer ':(exclude)viewer/data' | tar -x -C "$dir"
    if [[ $1 == social ]]; then
        git archive "$sha" lab/world-v6/80-social | tar -x -C "$dir"
    fi
    # Common crates are cached, but do not allow cargo to reuse a path dependency
    # of the same version after a change of sources.
    (
        cd "$dir"
        if [[ $1 == social ]]; then
            cargo clean --locked -p aiworld-core -p aiworld-server -p aiworld-app
        fi
        AIWORLD_VERSION="$3" cargo build --locked --bin AIWorld
        cp "$CARGO_TARGET_DIR/debug/AIWorld" ./AIWorld
        ./AIWorld --version
        sha256sum AIWorld > binary.sha256
        echo "$sha" > commit.txt
    )
}
build preview 379fed83f12f7ed9c58a40473b996f5cbbbf45a5 0.3.2
build social b04196908765215c8391114090dabdac032dd2ef lab-80
