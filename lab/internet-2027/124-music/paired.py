"""Fresh processes, interleaved order, equality on journal and R6 state."""
import json
from pathlib import Path
import subprocess
import sys


def measure(binary, seed):
    return json.loads(subprocess.check_output(
        [sys.executable, Path(__file__).with_name("baseline.py"), binary, str(seed)], text=True))


def stable(row):
    return {k: v for k, v in row.items() if k not in ("run_ms", "child_hwm_kib")}


if __name__ == "__main__":
    assert __debug__ and len(sys.argv) > 3
    repeated = {}
    for i, seed in enumerate(map(int,sys.argv[3:])):
        tests = [("base",sys.argv[1]),("off",sys.argv[2])]
        if i%2:
            tests.reverse()
        rows = {k: measure(binary,seed) for k,binary in tests}
        assert stable(rows["base"]) == stable(rows["off"])
        world = stable(rows["base"])
        assert repeated.setdefault(seed,world) == world
        numbers = {k: {m: r[m] for m in ("run_ms","child_hwm_kib")} for k,r in rows.items()}
        print(json.dumps({**world,"execution_order":list(rows),"match":True,**numbers}),flush=True)
