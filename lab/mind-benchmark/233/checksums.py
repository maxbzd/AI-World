"""Verify all shipped report/source bytes against the manifest pinned by the candidate commit."""
import hashlib,json
from pathlib import Path
p=Path(__file__).resolve().parent;m=json.loads((p/'manifest.json').read_text())
if {s.name for s in p.iterdir() if s.name not in ('manifest.json','__pycache__')}!=set(m['files']):raise SystemExit('unexpected package entries')
for n,meta in m['files'].items():
    f=p/n
    if f.is_symlink() or not f.is_file():raise SystemExit('invalid type: '+n)
    b=f.read_bytes()
    if len(b)!=meta['bytes'] or hashlib.sha256(b).hexdigest()!=meta['sha256']:raise SystemExit('corrupt: '+n)
print('OK',len(m['files']),'SHA-256 checks; the Git commit is the external trust anchor')
