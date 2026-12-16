"""Store a single matched local inference run. No network, no automatic fallback."""
import argparse
import json
import time
from pathlib import Path

from sample import samples
from dossier import plan
from facts import outline
from selector import Selector, select


def collect():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("exe", type=Path)
    cli.add_argument("gguf", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--tmpfs", action="store_true")
    args = cli.parse_args()
    t = time.monotonic()
    ai = Selector(args.exe, args.gguf, tmpfs=args.tmpfs)
    print("Verify once, ms:", round(1000 * (time.monotonic() - t)), flush=True)
    with args.output.open("x", encoding="utf-8") as out:
        for key, text, _, seed in samples():
            start = time.monotonic()
            picks, calls = select(ai.ask, outline(plan(text)), seed)
            elapsed = round(1000 * (time.monotonic() - start))
            row = dict(key=key, seed=seed, picks=picks, ms=elapsed, calls=calls)
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=out, flush=True)
            if len(picks) != 2:
                raise ValueError(calls[-1]["problem"])


if __name__ == "__main__":
    collect()
