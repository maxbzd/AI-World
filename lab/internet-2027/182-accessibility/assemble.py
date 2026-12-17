"""Build a disposable UI comparison, keeping all external pins outside the PR."""
from pathlib import Path
from subprocess import check_output, run
import sys

BASE = '5f3e190d7498f94ad6a0635a7e2181822f46b224'
INTERNET = 'b3779cda835413c33c195e8c1937992ba5e9a599'
CHECK = '985ed0fa795c5c8cc026afc8ad3e9f4d36d7a0e5'
root = Path(__file__).resolve().parents[3]
lab = Path(sys.argv[1]).resolve()
dst = Path(sys.argv[2]).resolve()
repo = lab.parents[2]


def git(repo, *args):
    return check_output(['git', *args], cwd=repo)


assert git(repo, 'rev-parse', 'HEAD').decode().strip() == CHECK
assert not git(repo, 'status', '--porcelain', '--untracked-files=no')
assert not dst.exists() and not dst.is_relative_to(root)
run([sys.executable, lab / 'assemble.py', '--browser-native', dst], check=True)
# Three shared hunks overlap other *imports/menu additions* in 101/103/104.
# Use each insertion verbatim at its base line; fail on ambiguity or drift.
for relative in git(repo, 'diff', '--name-only', BASE, INTERNET, '--', 'viewer').decode().splitlines():
    path = dst / relative
    source = git(repo, 'show', f'{INTERNET}:{relative}')
    if relative.startswith('viewer/app/internet/'):
        assert not path.exists()
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(source)
    else:
        from difflib import SequenceMatcher
        base = git(repo, 'show', f'{BASE}:{relative}').splitlines(keepends=True)
        lines = source.splitlines(keepends=True)
        target = path.read_bytes()
        for op, i, j, a, b in SequenceMatcher(a=base, b=lines, autojunk=False).get_opcodes():
            if op == 'equal':
                continue
            if op == 'insert':
                i -= 1
                a -= 1
            old = b''.join(base[i:j])
            assert old and target.count(old) == 1, (relative, old)
            target = target.replace(old, b''.join(lines[a:b]))
        path.write_bytes(target)
diff = git(root, 'diff', BASE, 'HEAD', '--', 'viewer')
run(['git', 'apply', '-C1'], cwd=dst, input=diff, check=True)
print('Temporary 107 --browser-native + 98 + 182:', dst)
