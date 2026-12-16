"""Cross-check the static R6 first response against #56, then rerun its CLI checks."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / "lab/world-v5/56-demand"


def check():
    source = (ROOT / "core/src/mock.rs").read_text(encoding="utf8")
    match = re.search(
        r'let text = if d.feedback.is_some\(\) \{\s+"[^"]+"\s+\} else \{\s+"([^"]+)"',
        source,
    )
    if not match:
        raise ValueError("inspect the first MockMind delivery again")
    fingerprint = hashlib.sha256(match[1].encode()).hexdigest()
    worlds = [json.loads(row) for row in (LAB / "worlds.ndjson").read_text().splitlines()]
    if len(worlds) != 12 or any(
        w["paid_text_hashes"] != ([fingerprint] if w["count"]["pay"] else [])
        or w["count"]["deliver"] != w["count"]["pay"]
        or w["count"]["revise"] for w in worlds
    ):
        raise ValueError("delivery coverage differs")
    totals = {k: sum(w["count"][k] for w in worlds) for k in
              ("accept", "deliver", "pay", "repeat_paid", "paid_late_delivery")}
    print("№56:", totals, "one SHA256:", fingerprint, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("exe", type=Path, nargs="?", help="also rerun the 12 actual worlds")
    args = p.parse_args()
    check()
    if args.exe:
        subprocess.run([sys.executable, "-B", str(LAB / "natural.py"), str(args.exe.resolve()),
                        "--verify", str(LAB / "worlds.ndjson")], check=True, cwd=ROOT)
