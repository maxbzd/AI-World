"""Assemble exact #107 follow-up sources for the native attachment check.

One temporary tree: native #104 attachment commands and normal #101 Viewer.
No copied PR diffs in the module and no replacement API or client.
"""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[3]
PART = Path('lab/internet-2027/107-webcheck')
INDEPENDENT = '7fac173cb080d2e0d16d8c0d5abbdf6138f2b201'
BROWSER = 'b214a9fb5f1ec740abed75a963c151a5f73c6dc6'
BASE102 = '61f5480875d8277557e97908ad7357605945e9bb'
BASE104 = 'd67c3708ece2f2c46abc564682b0d6eb6a0e6011'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def prepare(out, builder, forms):
    if out.exists() or out.is_relative_to(ROOT):
        raise ValueError('Choose a new directory outside the checkout')
    for older, sha in [(BASE102,builder),(BASE104,forms)]:
        if git('rev-parse', sha+'^{commit}').decode().strip() != sha:
            raise ValueError('Pass full published commit SHAs')
        git('merge-base', '--is-ancestor', older, sha)
    recipe = out/'recipe'
    recipe.mkdir(parents=True)
    files = [PART/name for name in ('assemble.py','manifest-followup.json',
                                   'owner.rs','desktop.py','route.py','followup.py')]
    files += ['viewer/app/webcheck','viewer/webcheck.html','viewer/app/ui/shell.js']
    with tarfile.open(fileobj=io.BytesIO(git('archive', INDEPENDENT, '--', *files))) as tree:
        tree.extractall(recipe, filter='data')
    subprocess.run(['git', 'init', '-q', recipe], check=True)
    objects = git('rev-parse', '--path-format=absolute', '--git-path', 'objects')
    (recipe/'.git/objects/info/alternates').write_bytes(objects)
    pack = recipe/PART/'manifest-followup.json'
    manifest = json.loads(pack.read_text())
    assert manifest['101']['sha'] == BROWSER
    assert manifest['102']['sha'] == BASE102
    assert manifest['104']['sha'] == BASE104
    manifest['102']['sha'], manifest['104']['sha'] = builder, forms
    pack.write_text(json.dumps(manifest,indent=2)+'\n')
    joint = out/'joint'
    subprocess.run([sys.executable, recipe/PART/'assemble.py', joint, '--follow-up'], check=True)
    server = (joint/'server/src/lib.rs').read_text()
    forms_src = (joint/'core/src/forms/mod.rs').read_text()
    assert '/api/forms/attachment-options' in server and 'Attach {' in forms_src, 'Native #104 attachment absent'
    assert (joint/'viewer/app/builder/form-attach.mjs').is_file()
    print(json.dumps(dict(builder=builder, forms=forms, browser=BROWSER, verification=INDEPENDENT)))


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('out',type=Path)
    args.add_argument('builder')
    args.add_argument('forms')
    plan = args.parse_args()
    prepare(plan.out.resolve(),plan.builder,plan.forms)
