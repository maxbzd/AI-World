"""Compile a temporary observer against Cargo's actual locked libraries."""
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENV = {k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')}


def build(root, exe, source='probe.rs', cfg=None):
    out = subprocess.check_output([
        'cargo', 'build', '--release', '--locked', '-p', 'aiworld-core',
        '--lib', '--message-format=json-render-diagnostics'
    ], cwd=root, text=True, env=ENV)
    deps, libs = set(), {}
    for line in out.splitlines():
        item = json.loads(line)
        for file in item.get('filenames', []):
            if file.endswith(('.rlib', '.so', '.dll', '.dylib')):
                deps.add('dependency=' + str(Path(file).parent))
            if file.endswith('.rlib'):
                libs[item['target']['name']] = file
        deps.update(item.get('linked_paths', []))
    command = ['rustc', '--edition=2024', '-O', str(HERE / source), '-o', str(exe)]
    if cfg:
        command += ['--cfg', cfg]
    for path in sorted(deps):
        command += ['-L', path]
    for lib in ['aiworld_core', 'anyhow', 'serde_json']:
        command += ['--extern', f'{lib}={libs[lib]}']
    subprocess.run(command, env=ENV, cwd=root, check=True)
