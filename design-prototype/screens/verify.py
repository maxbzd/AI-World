"""Check the active screenshot set in design-prototype/README.md, not the archive."""
import hashlib
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, msg):
    if not ok:
        raise SystemExit(msg)


def local(name):
    path = (root / name).resolve()
    require(root in path.parents and path.is_file(), 'Missing or external: ' + name)
    return path


readme = (root / 'README.md').read_text(encoding='utf-8')
active, marker, _ = readme.partition('\n## Архив')
require(marker and '![Сцена' in active, 'Missing archive boundary or Scene screenshot')
links = re.findall(r'\]\(([^)]+)\)', active)
proofs = [x for x in links if re.fullmatch(r'screens/[0-9a-f]{12}/proof\.json', x)]
require(len(proofs) == 1, 'Link exactly one versioned screenshot set')
proof = json.loads(local(proofs[0]).read_text(encoding='utf-8'))
manifest = proof['manifest']
# Git for Windows may use CRLF for these two text files. Never normalize media.
manifest_bytes = local(manifest).read_bytes().replace(b'\r\n', b'\n')
manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
folder = 'screens/' + manifest_sha[:12] + '/'
require(manifest in links and proof['manifest_sha256'] == manifest_sha and
        proofs[0] == folder + 'proof.json', 'UI manifest does not match screenshot set')
# Also reject a stale but internally consistent gallery when the default launcher changes.
launcher = local('play.py').read_bytes().replace(b'\r\n', b'\n')
blob = hashlib.sha1(b'blob %d\0' % len(launcher) + launcher, usedforsecurity=False).hexdigest()
require(proof.get('play_py_git_blob') == blob and manifest_sha.encode() in launcher,
        'The default launcher does not match this gallery')
media = {x for x in links if re.search(r'\.(jpe?g|png|webp|avif|gif|svg|mp4|webm)\b', x, re.I)}
expected = {folder + name: sha for name, sha in proof['sha256'].items()}
require(media and media == set(expected), 'Missing screenshot or mixed releases')
for link, sha in expected.items():
    require(local(link).parent == local(proofs[0]).parent and digest(local(link)) == sha,
            'Wrong capture: ' + link)
print('OK:', proof['release'], manifest_sha[:12], len(media), 'captures')
