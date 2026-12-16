"""Compare a read-only probe on two fresh real Desktop saves per seed."""
import json
import os
from pathlib import Path
import sys
import tempfile

from desktop import desktop


def probe(seed):
    with tempfile.TemporaryDirectory() as root, desktop(Path(root), os.environ['BASE']) as app:
        wid = app.create(seed)
        start = app.snapshot()
        statuses = [app.api('/api/'+name+'?world_id='+wid, expected=404)
                    for name in ('builder', 'forms')]
        assert start == app.snapshot()
        return dict(seed=seed, **start, status=statuses)


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) > 1
    for seed in map(int, sys.argv[1:]):
        result = probe(seed)
        assert probe(seed) == result
        print(json.dumps(result))
