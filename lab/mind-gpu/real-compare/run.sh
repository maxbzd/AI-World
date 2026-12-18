#!/bin/sh
# No login, keys, external generation, SaaS job, or hidden tests. Requires git + Python.
set -eu
base=$(cd "$(dirname "$0")" && pwd)
benchsha=a376f41637a068887eca5fb10e778356b13cdab0
[ "$#" -ge 1 ] || { echo 'usage: sh run.sh replay | collect NEW_DIRECTORY' >&2; exit 2; }
op=$1; shift
case "$op:$#" in replay:0|collect:1) ;; *) exit 2 ;; esac
cache=$(mktemp -d)
trap 'rm -rf -- "$cache"' EXIT
mkdir "$cache/bench"
# Prefer a caller-supplied checkout with the pinned objects, including a private authenticated checkout.
repo=$(git -C "$base" rev-parse --show-toplevel)
if ! GIT_NO_LAZY_FETCH=1 git -C "$repo" cat-file -e "$benchsha^{commit}" 2>/dev/null; then
    # Isolated fetch; never changes the user's branches, working tree or FETCH_HEAD.
    git init --bare -q "$cache/git"
    git -C "$cache/git" fetch -q --depth=1 "$(git -C "$repo" remote get-url origin)" "$benchsha"
    repo="$cache/git"
fi
for name in bench.py protocol.json registration-v2.json; do
    git -C "$repo" show "$benchsha:lab/mind-gpu/benchmark/$name" > "$cache/bench/$name"
done
if [ "$op" = replay ]; then
    python3 -B "$base/compare.py" replay "$cache/bench" "$base/evidence" --sealed
    BENCH205_DIR="$cache/bench" python3 -B -m unittest discover -s "$base" -p 'test_compare.py'
    exit
fi
[ ! -e "$1" ] || { echo 'destination exists; use replay, not a second attempt' >&2; exit 2; }
[ "$(uname -sm)" = 'Linux x86_64' ] || { echo 'pinned collector supports Linux x86_64 only' >&2; exit 2; }
# Literal unauthenticated HTTPS downloads of public assets only. No inference endpoints.
fetch() { curl --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 300 --max-filesize "$3" --output "$2" "$1"; }
fetch 'https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf' "$cache/q.gguf" 491400032
fetch 'https://github.com/ggml-org/llama.cpp/releases/download/b7300/llama-b7300-bin-ubuntu-x64.tar.gz' "$cache/runtime.tar.gz" 16048624
(cd "$cache"; printf '%s\n' '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  q.gguf' 'f4c4c9a7e69da3cedf9fc5ab7c261b1765a6dbc8b0a5f1913e7d08021cfe1887  runtime.tar.gz' | sha256sum -c -; tar --no-same-owner -xf runtime.tar.gz)
python3 -B "$base/compare.py" collect "$cache/bench" "$1" --server "$cache/llama-b7300/llama-server" --weight "$cache/q.gguf"
