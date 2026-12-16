"""Isolated R6 compatibility probe. Never merge refs or alter the current tree."""
from pathlib import Path
import re
import subprocess
import sys

BASE = '5f3e190d7498f94ad6a0635a7e2181822f46b224'
HISTORY = 'bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0'
lab = Path(__file__).resolve().parent
root = lab.parents[2]
dest = Path(sys.argv[1]).resolve()
if dest.exists():
    raise FileExistsError(dest)


def git(where, *args):
    return subprocess.check_output(['git', *args], cwd=where)


# The only inputs are local git objects; fetch PR #69 *before* this step.
head = git(root, 'rev-parse', 'HEAD').decode().strip()
diff = git(root, 'diff', BASE, HISTORY, '--', 'core')
git(root, 'clone', '--shared', '--no-checkout', str(root), str(dest))
git(dest, 'sparse-checkout', 'init', '--cone')
git(dest, 'sparse-checkout', 'set', 'core', 'app/src', 'server/src',
    'data/initiative-needs', 'data/initiative-needs-atlas', 'data/taxonomy',
    'data/world/cities', 'data/world/kyiv-2019', 'lab/world-v6/80-social',
    'lab/idea_diversity', 'lab/initiatives', 'lab/internet-2027/112-sources')
git(dest, 'switch', '--detach', head)
subprocess.run(['git', 'apply', '--3way'], cwd=dest, input=diff, check=False)

# These exact two versions touch the same insertions. Keep both validators
# before applying either effect. One native apply and two checked counters.
for name, conflicts in {'model': 1, 'replay': 4, 'sim': 2,
                        'store': 2, 'studio': 1, 'world': 3}.items():
    def resolve(match):
        ours, theirs = match.groups()
        if name == 'sim' and 'sim.world.apply' in ours:
            return (theirs.splitlines(keepends=True)[0] + ours + '        }\n'
                    + theirs[theirs.index('        if !saved'):])
        if name == 'sim':
            return ours + '    }\n\n' + theirs
        if name == 'store' and 'receipt' in ours:
            return ours + '            }\n' + theirs
        if name == 'studio':
            return theirs + '        self.world.sources.revision = self.world.journal_revision;\n'
        if name == 'world' and 'sources.observe' in ours:
            return theirs + ours
        return ours + theirs

    path = dest / f'core/src/{name}.rs'
    result, n = re.subn(r'^<<<<<<< ours\n(.*?)^=======\n(.*?)^>>>>>>> theirs\n',
                         resolve, path.read_text(), flags=re.M | re.S)
    if n != conflicts:
        raise ValueError(f'Unexpected patch/context for {name}: {n}, inspect manually')
    path.write_text(result)
    git(dest, 'add', str(path))
if git(dest, 'diff', '--name-only', '--diff-filter=U'):
    raise RuntimeError('Unexpected unresolved conflict')
# №93 includes a pinned fixture at compile time, even under a test filter.
fixture = 'lab/internet-2027/93-history/campaign.rs'
(dest / fixture).parent.mkdir(parents=True, exist_ok=True)
(dest / fixture).write_bytes(git(root, 'show', HISTORY + ':' + fixture))
(dest / 'core/examples/joined112.rs').write_bytes((lab / 'joined93.rs').read_bytes())
print(f'R6 {head} + history {HISTORY}, core only; no merge/commit.')
