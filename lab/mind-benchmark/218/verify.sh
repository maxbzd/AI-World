#!/usr/bin/env bash
# Optional read-only compiler cache: only for a trusted local build whose source matches both pins.
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd); r=$(cd "${1:?Git repository containing both objects}" && pwd)
mkdir "${2:?NEW output directory}"; o=$(cd "$2" && pwd)
b=ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3
s=213b0c311d43d9e4e118c4194d90b493cf4de68e
if [[ ${3:-} == --negative ]]; then exec python3 -B "$d/audit.py" negative; fi
python3 -B "$d/manifest.py" | cmp - "$d/manifest.json"
mkdir "$o/base" "$o/contract" "$o/replay"
git -C "$r" archive "$b" Cargo.toml Cargo.lock core app/Cargo.toml app/src/main.rs server/Cargo.toml server/src/lib.rs data .cargo lab/initiatives/weights.json lab/study-v1.json lab/fixtures.json lab/idea_diversity lab/world-v6/80-social/run.rs | tar -x -C "$o/base"
git -C "$r" archive "$s" lab/mind-benchmark/211 | tar -x -C "$o/contract"
set +e; python3 -B "$d/audit.py" negative; red=$?; set -e; test "$red" = 2
if [[ -n ${TRUSTED_SOURCE:-} || -n ${TRUSTED_TARGET:-} ]]; then
  : "${TRUSTED_SOURCE:?require local previously built unmodified source}" "${TRUSTED_TARGET:?require corresponding local Cargo target}"
  for p in core/src core/Cargo.toml Cargo.lock Cargo.toml; do diff -qr "$o/base/$p" "$TRUSTED_SOURCE/$p"; done
  rt=$TRUSTED_TARGET/debug/build; args=(); for p in "$rt"/*/*/out; do args+=(-L "dependency=$p"); done
  one(){ local -a matches=();mapfile -t matches < <(find "$rt" -type f -name "$1"); [[ ${#matches[@]} == 1 ]] || { echo "ambiguous cache: $1" >&2; return 1; };printf '%s' "${matches[0]}"; }
  corelib=$(one 'libaiworld_core*.rlib');anylib=$(one 'libanyhow*.rlib');jsonlib=$(one 'libserde_json*.rlib');sqlite=$(one 'libsqlite3.a');crypto=$(one '*crypto*.a')
  exe="$o/bench218"
  rustc --edition=2024 -C debuginfo=0 --crate-name=bench218 "$d/probe.rs" -o "$exe" "${args[@]}" --extern aiworld_core="$corelib" --extern anyhow="$anylib" --extern serde_json="$jsonlib" -L "native=$(dirname "$sqlite")" -L "native=$(dirname "$crypto")"
else
  mkdir -p "$o/base/core/examples";cp "$d/probe.rs" "$o/base/core/examples/bench218.rs"
  export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$o/target} CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
  cargo build --manifest-path "$o/base/Cargo.toml" --offline --locked -j1 -p aiworld-core --example bench218
  exe=$CARGO_TARGET_DIR/debug/examples/bench218
fi
python3 -B "$d/test218.py"
python3 -B "$d/core_run.py" "$exe" "$o/base/data/world/kyiv-2019" > "$o/replay/core.json"
python3 -B "$d/suite.py" "$o/replay/core.json" "$o/replay"
for f in core.json results.json coverage.jsonl; do cmp "$o/replay/$f" "$d/$f"; done
python3 -B "$o/contract/lab/mind-benchmark/211/validate" rows coverage "$o/replay/coverage.jsonl"
set +e;python3 -B "$d/suite.py" strict "$o/replay/core.json"; strict=$?;set -e; test "$strict" = 1
echo 'Reproduction verified. Strict atlas contract remains RED, intentionally not waived.'
