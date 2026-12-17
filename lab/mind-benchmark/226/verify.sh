#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "${1:?exact git objects 203,211 and base required}" && pwd);mkdir "${2:?new directory}";out=$(cd "$2" && pwd)
cd "$here"; PY=python3
if "$PY" -B pack.py red; then echo "negative control unexpectedly accepted" >&2; exit 1;else test "$?" = 2;fi
"$PY" -B pack.py check
"$PY" -B -m unittest -q test226
"$PY" -B paths.py check
mkdir "$out/train-source" "$out/format"
for file in train.jsonl train_targets.jsonl;do if test -n "${TRAIN203_DIR:-}";then cp "$TRAIN203_DIR/$file" "$out/train-source/$file";else git -C "$repo" show "522d9169de703aadf66ebd86b2e2e42409e6036b:lab/mind-free/203/data/$file" > "$out/train-source/$file";fi;done
"$PY" -B sources.py "$out/train-source" > "$out/source-audit.json";cmp source-audit.json "$out/source-audit.json"
git -C "$repo" archive 213b0c311d43d9e4e118c4194d90b493cf4de68e lab/mind-benchmark/211 | tar -x -C "$out/format"
v="$out/format/lab/mind-benchmark/211/validate";"$PY" -B pack.py public > "$out/wire.jsonl";"$PY" -B "$v" model-input "$out/wire.jsonl" > "$out/model-input.jsonl";PYTHONPATH="$(dirname "$v")" "$PY" -B -c 'import bench211 as b;from pathlib import Path;b.check(b.schema("manifest"),b.decode(Path("manifest.json").read_text()))'
"$PY" -B -c 'from pack import *;a=readrows(Path(sys.argv[1]));b=readrows(Path(sys.argv[2]));ck(len(a)==len(b)==60 and all(y=={"observation":x["observation"],"allowed_tools":[]} for x,y in zip(a,b)),"unexpected view")' "$out/wire.jsonl" "$out/model-input.jsonl"
bash "$here/play.sh" "$repo" "$out/played";cmp core.jsonl "$out/played/core.jsonl"
echo "cpu train packet verified; no model or cloud execution"
