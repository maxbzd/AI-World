#!/bin/bash
# Run from a local Git repository with the five pinned Git objects already present.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$here" rev-parse --show-toplevel)
export GIT_DIR=$(git -C "$repo" rev-parse --absolute-git-dir)
export GIT_ALLOW_PROTOCOL='' GIT_NO_LAZY_FETCH=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 CUDA_VISIBLE_DEVICES=''
: "${ML_PYTHON:?absolute path to CPU Python environment matching 204/requirements.txt}"
: "${KERNEL_PYTHON:?absolute path to local QA Python with nbformat and ipykernel}"
work=$(mktemp -d); trap 'rm -rf -- "$work"' EXIT
python -B - "$here" "$work" <<'PY'
import ast,pathlib,sys,subprocess
here,out=map(pathlib.Path,sys.argv[1:])
pin=next(ast.literal_eval(x.value) for x in ast.parse((here/'audit.py').read_text()).body if isinstance(x,ast.Assign) and any(isinstance(k,ast.Name) and k.id=='PIN' for k in x.targets))
for n,rev in pin.items():
    root=f'lab/mind-free/{n}/'
    for name in subprocess.check_output(['git','ls-tree','-r','--name-only',rev,root]).decode().splitlines():
        p=out/name
        if not name.startswith(root) or '..' in pathlib.Path(name).parts:raise ValueError(name)
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(subprocess.check_output(['git','show',rev+':'+name]))
PY
cd "$work/lab/mind-free/202"; python -B build.py --check; python -B check_notebook.py
unset GIT_DIR
for n in 203 204 205 207; do
 cd "$work/lab/mind-free/$n"
 if [[ $n == 204 ]]; then "$ML_PYTHON" -B -m unittest discover; else python -B -m unittest discover; fi
done
cd "$here"; sha256sum -c prereg.sha256; python -B -m unittest test_blind
python -B audit.py --kernel-python "$KERNEL_PYTHON" --ml-python "$ML_PYTHON" "$@"
