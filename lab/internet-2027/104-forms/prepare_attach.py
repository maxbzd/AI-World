"""Native Attach against #107's exact follow-up assembler, in a new directory."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[3]
CHECK = Path('lab/internet-2027/107-webcheck')
PIN_107 = '7fac173cb080d2e0d16d8c0d5abbdf6138f2b201'
PIN_102_CONTROL = '61f5480875d8277557e97908ad7357605945e9bb'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def prepare(out, forms, editor):
    if out.exists() or out.is_relative_to(ROOT):
        raise ValueError('Use a new directory outside the checkout')
    for sha in (PIN_107, forms, editor):
        if git('rev-parse', sha+'^{commit}').decode().strip() != sha:
            raise ValueError('Pass exact full commit SHAs')
    tree = out/'recipe'
    tree.mkdir(parents=True)
    files = [CHECK/f for f in ('assemble.py', 'manifest-followup.json', 'owner.rs', 'desktop.py')]
    files += ['viewer/app/webcheck', 'viewer/webcheck.html', 'viewer/app/ui/shell.js']
    with tarfile.open(fileobj=io.BytesIO(git('archive', PIN_107, '--', *files))) as tar:
        tar.extractall(tree, filter='data')
    subprocess.check_call(['git', 'init', '-q', tree])
    (tree/'.git/objects/info/alternates').write_bytes(
        git('rev-parse', '--path-format=absolute', '--git-path', 'objects'))
    manifest = tree/CHECK/'manifest-followup.json'
    pins = json.loads(manifest.read_text())
    assert pins['102']['sha'] == PIN_102_CONTROL
    pins['102']['sha'] = editor
    pins['104']['sha'] = forms
    manifest.write_text(json.dumps(pins,indent=2)+'\n')
    subprocess.check_call([sys.executable, tree/CHECK/'assemble.py', out/'joint', '--follow-up'])
    print('Exact #104, #102, #107:', forms, editor, PIN_107, flush=True)


if __name__ == '__main__':
    prepare(Path(sys.argv[1]).resolve(), sys.argv[2],
            sys.argv[3] if len(sys.argv)>3 else PIN_102_CONTROL)
