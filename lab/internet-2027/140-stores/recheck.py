"""Negative controls on copied evidence only; these are not game runs."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).parent.resolve()


def audit(folder):
    return subprocess.run([sys.executable, str(root / 'audit.py'), str(folder)],
                          capture_output=True, text=True)


def check(folder, name, path, wrong):
    file = folder / (name + '.jsonl')
    rows = file.read_text().splitlines()
    first = json.loads(rows[0])
    obj = first
    for key in path[:-1]:
        obj = obj[key]
    if obj[path[-1]] == wrong:
        raise ValueError('mutation did not change evidence')
    obj[path[-1]] = wrong
    rows[0] = json.dumps(first)
    file.write_text('\n'.join(rows) + '\n')
    result = audit(folder)
    if result.returncode == 0 or 'AssertionError' not in result.stderr:
        raise ValueError((name, path, result.stderr))
    print(name, *path, 'rejected')
    shutil.copy(root / file.name, file)


with TemporaryDirectory() as temp:
    folder = Path(temp)
    for file in root.glob('*.jsonl'):
        shutil.copy(file, folder)
    clean = audit(folder)
    clean.check_returncode()
    if json.loads(clean.stdout) != json.loads((root / 'summary.json').read_text()):
        raise ValueError('summary mismatch')
    check(folder, 'holdout', ('changed', 'paid', 'tills', 0), 30012344)
    check(folder, 'fresh', ('changed', 'after', 'buyers', 2), 0)
    check(folder, 'fresh', ('repeat',), 'different')
    check(folder, 'race', ('extra_sales',), 1)
    check(folder, 'handover', ('received',), 3)
    check(folder, 'handover', ('remaining_free', 4, 1), 1)
    check(folder, 'joint', ('rejected',), ['price'])
    check(folder, 'fresh-ui', ('retry',), 'applied')
    check(folder, 'fresh-ui', ('external',), ['external request'])
    if audit(folder).stdout != clean.stdout:
        raise ValueError('dirty evidence after restoring controls')
