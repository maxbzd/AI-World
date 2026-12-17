"""Verify exact scoped manifest, fail closed on substitution, omission or extras."""
import hashlib,json,sys
from pathlib import Path
def verify(root):
    root=Path(root)
    manifest=json.loads((root/"manifest.json").read_bytes())
    listed=manifest["files"]
    actual={p.name for p in root.iterdir() if p.name not in ("manifest.json","__pycache__")}
    if set(listed)!=actual:raise ValueError("unexpected/missing payload")
    for n,m in listed.items():
        p=root/n
        if not p.is_file() or p.is_symlink():raise ValueError("not regular file")
        b=p.read_bytes()
        if m!={"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b)}:raise ValueError("file mismatch: "+n)
    print("verified",len(listed),"payload files; external commit identity still required")
if __name__=="__main__":
    try:verify(Path(__file__).parent)
    except (OSError,KeyError,ValueError) as e:print(e,file=sys.stderr);sys.exit(2)
