"""Optional: one independent core source tree per PR, no git merge or network."""
from pathlib import Path
import tempfile

from lab_engine import ROOT, build, execute, staged

REVISIONS = {
    'editor43': '057618a7435738b293cfade3d76ec6d697452300',
    'lives44': '9a65fa750049abda370c75aa6ad79ab370670f9e',
}


def check(tmp, original):
    old = tmp / 'prior.db'
    execute(original, 'new', old, 43011, 24, 40)
    for cfg, sha in REVISIONS.items():
        print(cfg, sha, flush=True)
        folder = tmp / cfg
        folder.mkdir()
        engine = staged(folder, core=sha)
        candidate = folder / 'check'
        build(engine, candidate, source='compat.rs', cfg=cfg)
        for rate in ([1610728, 0] if cfg == 'editor43' else [None]):
            world = folder / f'world-{rate}.db'
            execute(original, 'new', world, 43011, 24, 30)
            print(execute(candidate, old, world, rate), flush=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='pay52-compat-') as temp:
        path = Path(temp)
        binary = path / 'r6'
        build(ROOT, binary)
        check(path, binary)
