#!/bin/bash
# Offline owner path. All write targets are in a new private directory outside the checkout.
set -euo pipefail
umask 077
if (( $# != 4 )); then
  echo 'usage: bash verify.sh LLAMA_HEADERS LLAMA_TAR_GZ MODEL_GGUF NEW_DIRECTORY' >&2
  exit 2
fi
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
old=$(realpath "$here/../../world-v5/45-local")
root=$(realpath "$here/../../..")
src=$(realpath -e -- "$1")
archive=$(realpath -e -- "$2")
model=$(realpath -e -- "$3")
out=$(realpath -m -- "$4")
if [[ $out == "$root" || $out == "$root/"* || -e $4 || -L $4 ]]; then
  echo 'choose a fresh directory outside the checkout' >&2
  exit 2
fi

(cd "$src"; sha256sum --check --quiet - <<'END'
e2659bfcc2b84af14beba0839be386cac364756e106273a0390de6c27d84c9b8  include/llama.h
d114067f9099c4a0e2bbc0625c676d4894d9cf0ea27168ee072c7de0e71bb51d  ggml/include/ggml-alloc.h
de38cfb226d5dd48df29deb882d178d3e49b6bfbf52a68e62a990c97e5603fde  ggml/include/ggml-backend.h
316279e004cdeb8e6ef78599acb602bf79a8abdf897fed9fd1914808c1518c6e  ggml/include/ggml-cpu.h
3586de1bc8a934b5c72339e2b6937b0641e8f149b512231e666f67de0736eea2  ggml/include/ggml-opt.h
3cedc5268f4e9be342a0ca67c20ef2b2fb813c91b8ac544d784605ad38be2849  ggml/include/ggml.h
108cb431b4e2c04e1ff1f1f21a8588a019da7d1f24ceca610d0d1ff0e24769fa  ggml/include/gguf.h
END
)
check() { printf '%s  %s\n' "$1" "$2" | sha256sum --check --quiet -; }
check 08fc96b1721f3ab3126757ed58be1ffee2761411e1b2e439040fad1b5098e3cf "$archive"
check 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db "$model"
mkdir -- "$out"
# A network-isolated user namespace maps only the caller, not release-builder UID 1001.
tar --no-same-owner --no-same-permissions -xzf "$archive" -C "$out"
lib="$out/llama-b13331"
if [[ ! -O "$lib/llama-completion" || ! -x "$lib/llama-completion" ]]; then
  echo 'runtime must be executable and owned by the current user' >&2
  exit 2
fi
check 7119bef261611b26f326f7c4da4dc3fdeb7bb28e2faf1ec392bda7b21215ef52 "$lib/llama-completion"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 TMPDIR="$out"
export LD_LIBRARY_PATH="$lib" HF_HUB_OFFLINE=1
(cd "$old"; python3 -B -m unittest -q)
cd "$here"
python3 -B -m unittest -q
g++ -std=c++17 -O2 -I"$src/include" -I"$src/ggml/include" "$old/extract.cpp" \
  -L"$lib" -Wl,-rpath,"$lib" -lllama -lggml -lggml-base -o "$out/extract"
python3 -B "$old/lora.py" "$out/extract" "$model" "$lib" "$out/previous.json"
sha256sum "$out/previous.json" "$old/evidence/motives.json"

generate() {
  env -i PATH="$PATH" LD_LIBRARY_PATH="$lib" HF_HUB_OFFLINE=1 TMPDIR="$out" \
    timeout 90 "$lib/llama-completion" --offline --no-warmup --no-repack \
    --no-conversation --no-display-prompt --no-context-shift --color off \
    -m "$model" -ngl 0 -t 2 -tb 2 -b 128 -ub 64 -c 256 -n 16 --temp 0 --seed 63 \
    -p 'После смены в трамвайном депо Света любит' </dev/null >"$out/$1.txt" 2>"$out/$1.log"
  grep -q '[^[:space:]]' "$out/$1.txt"
}
generate before
python3 -B run.py "$out/extract" "$model" "$lib" "$out/result.json" \
  --probe 'Музыкант не собирается покупать студию, он хочет получать оклад в оркестре.' \
  --probe 'Музыкант уходит из оркестра, чтобы открыть свою платную студию.' \
  --probe 'Музыкант играет только ради встреч с друзьями, денег не возьмёт.'
generate after
cmp "$out/before.txt" "$out/after.txt"
sha256sum "$out/before.txt" "$out/after.txt"
python3 -B score.py "$out/result.json" >"$out/summary.json"
echo "OK: $out/summary.json"
