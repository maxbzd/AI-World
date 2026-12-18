"""Verify the delivered audited bytes. No network, no SQLite mutation."""
import hashlib
import json
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[2]
manifest = json.loads((here / "manifest.json").read_text())
for name, digest in manifest["sha256"].items():
    actual = hashlib.sha256((root / name).read_bytes()).hexdigest()
    if actual != digest:
        raise SystemExit(f"SHA256 mismatch: {name}")
print(f"checked {len(manifest['sha256'])} file hashes")
