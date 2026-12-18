"""Verify shipped files, independent of whether the checkout also contains other tasks."""
from hashlib import sha256
from pathlib import Path
import json

root = Path(__file__).resolve().parents[3]
manifest = json.loads((root / "lab/mind-first-run/237/manifest.json").read_text())
for name, expected in manifest["candidate_sha256"].items():
    actual = sha256((root / name).read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit(f"SHA-256 mismatch: {name} ({actual} != {expected})")
print(f"{len(manifest['candidate_sha256'])} candidate inputs and outputs verified")
