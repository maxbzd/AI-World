"""Reproduce #42 and a controlled duplicate, without changing any save."""
from build import ROOT, ENV, build
from pathlib import Path
import subprocess
import tempfile
import json

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        probe = Path(d) / 'probe'
        build(ROOT, probe)
        data = subprocess.check_output([str(probe), d], text=True, cwd=ROOT, env=ENV)
        print(data, end='')
        for row in data.splitlines():
            record = json.loads(row)
            if record['extra'] != record['paid']:
                raise SystemExit('Baseline duplicate behavior changed')
