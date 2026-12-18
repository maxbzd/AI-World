"""Local packaging and receipt audit. No executor, network or secret access."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def digest(b):
    return hashlib.sha256(b).hexdigest()


def verified_payload(root=ROOT):
    entry = json.loads((root/"manifest.json").read_bytes())["transfer"]
    if set(entry) != {"run236.py"}:
        raise ValueError("transfer allowlist changed")
    path = root/"run236.py"
    if path.is_symlink():
        raise ValueError("runner symlink")
    b = path.read_bytes()
    receipt = {"bytes":len(b),"sha256":digest(b)}
    if entry["run236.py"] != receipt:
        raise ValueError("runner digest or size")
    job = json.loads((root/"job244.json").read_bytes())
    if (job["package_sha256"],job["source_utf8_bytes"],job["submit_enabled"]) != (receipt["sha256"],len(b),False):
        raise ValueError("job digest, length or inactive flag")
    return b


def build(out):
    b = verified_payload()
    # Empty dir created by caller is okay. Never overwrite an existing byte.
    out.mkdir(mode=0o700, exist_ok=True)
    if out.is_symlink() or any(out.iterdir()):
        raise ValueError("destination not empty")
    with (out/"run236.py").open("xb") as f:
        f.write(b)
    return {"files":1,"bytes":len(b),"sha256":digest(b),"external_calls":0}


if __name__ == "__main__":
    p=argparse.ArgumentParser(__doc__)
    p.add_argument("new_directory",type=Path)
    print(json.dumps(build(p.parse_args().new_directory),sort_keys=True))
