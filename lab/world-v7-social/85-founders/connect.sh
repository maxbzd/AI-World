#!/bin/sh
# Run only from the repository root of a disposable checkout, without prior wiring.
set -eu
L=lab/world-v7-social/85-founders
test -f "$L/wiring.patch"
test -f core/src/founders/mod.rs
test ! -e core/examples/founders85.rs
test ! -e core/examples/stock85.rs
git apply --check "$L/wiring.patch"
git apply "$L/wiring.patch"
cp "$L/run.rs" core/examples/founders85.rs
cp "$L/stock.rs" core/examples/stock85.rs
