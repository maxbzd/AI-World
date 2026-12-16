"""Prepare the pinned #107 recipe with the new #102 authority, outside the repo.

No other branch is changed. Run the ordinary post-fix consent/desk checks from
recheck107_http.py, not the old reproduction.
"""
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[3]
LAB = Path('lab/internet-2027/107-webcheck')
PIN107 = '2ae6cbf3183c9da1e40ef99ce1c00a0d7de8e959'
REGISTRY = 'ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e'
TEMPLATES = '8bd0fd6892cfd5e0e89f2f130b4e6ce311a170de'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def prepare(out, sha):
    if out.exists() or out.is_relative_to(ROOT):
        raise ValueError('Choose a new folder outside the checkout')
    if git('rev-parse', sha+'^{commit}').decode().strip() != sha:
        raise ValueError('Pass the full published #102 commit')
    src = out/'recipe'
    src.mkdir(parents=True)
    archive = git('archive', PIN107, '--', LAB/'assemble.py', LAB/'manifest.json',
                  LAB/'owner.rs', LAB/'desktop.py', 'viewer/app/webcheck',
                  'viewer/webcheck.html', 'viewer/app/ui/shell.js')
    with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
        tree.extractall(src, filter='data')
    subprocess.check_call(['git', 'init', '-q', src])
    objects = git('rev-parse', '--path-format=absolute', '--git-path', 'objects').decode().strip()
    (src/'.git/objects/info/alternates').write_text(objects+'\n')
    manifest = src/LAB/'manifest.json'
    pins = json.loads(manifest.read_text())
    assert pins['92']['sha'] == REGISTRY and pins['103']['sha'] == TEMPLATES
    assert pins['102']['sha'] == '1dcf61eedc342431489bbd8a74a573050c7deeef'
    pins['102']['sha'] = sha
    manifest.write_text(json.dumps(pins,indent=2)+'\n')
    recipe = src/LAB/'assemble.py'
    body = recipe.read_text()
    start = body.index('    # №92 Public alone does not grant identity visibility.')
    end = body.index("    before('registry/bridge'", start)
    body = body[:start]+body[end:]
    before = r'fn registered(_: &World, _: &str, _: u64, _: u32) -> bool {\n    false\n}'
    after = r'fn registered_access(_: &World, _: &str, _: u64, _: u32) -> SiteAccess {\n    SiteAccess::Closed\n}'
    assert body.count(before) == 1
    recipe.write_text(body.replace(before,after))
    subprocess.check_call([sys.executable,recipe,out/'joint'])


if __name__ == '__main__':
    prepare(Path(sys.argv[1]).resolve(), sys.argv[2])
