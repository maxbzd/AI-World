#!/usr/bin/env bash
# Cross-compiles the Windows executables from Linux and packs them with the data and the viewer.
# Needs: rustup target add x86_64-pc-windows-gnu; apt install gcc-mingw-w64-x86-64.
set -euo pipefail
cd "$(dirname "$0")/.."
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-target-win}"
cargo build --release --target x86_64-pc-windows-gnu -p aiworld-core -p aiworld-server
python3 scripts/make_zip.py "$CARGO_TARGET_DIR/x86_64-pc-windows-gnu/release" "${1:-dist/AI-World-Windows.zip}"
