"""Break four copied synthetic scenarios to check that audit.py is sensitive."""
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

from audit import inspect


def damage(path):
    inspect(path)
    cases = [
        ('foreign publication', 84, '$.effects[0][1].record.command.target.source_seq', 34),
        ('future version', 84, '$.effects[0][1].record.command.target.version', 2),
        ('wrong recipient', 85, '$.actions[0].effects[0][1].target', 19),
        ('reversed opinion', 86, '$.effects[0][1].record.effect.opinion.index', 66),
    ]
    for label, seq, field, replacement in cases:
        with TemporaryDirectory() as d:
            clone = Path(d) / 'copy'
            shutil.copytree(path, clone)
            with sqlite3.connect(clone / 'world.db') as db:
                changed = db.execute(
                    'UPDATE events SET payload=json_set(payload,?,?) WHERE seq=?',
                    (field, replacement, seq))
                if changed.rowcount != 1:
                    raise RuntimeError(f'wrong input: {seq}')
            try:
                inspect(clone)
            except (AssertionError, KeyError):
                print(f'rejected: {label} at {seq}')
            else:
                raise RuntimeError(f'missed {label}')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    damage(Path(sys.argv[1]))
