"""One repeatable entry point for #21, including paired performance guardrails."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "scripts/overview"
BROWSER = [sys.executable, "-u", SUITE / "browser.py"]


def paired(rows, seeds):
    assert len(rows) == 4 * len(seeds), "unexpected or duplicate samples"
    for row in rows:
        assert row["n"] in (50, 1000) and row["seed"] in seeds and type(row["old"]) is bool
        assert row["digest"] != row["final"], "world failed to advance"
        assert 0 < row["api"] <= row["requests"] and row["update_api"] > 0
        assert 0 <= row["render"] <= row["first"] and 0 <= row["repaint"] <= row["settle"]
    for size in (50, 1000):
        pairs = {(r["seed"], r["old"]): r for r in rows if r["n"] == size}
        assert len(pairs) == 2 * len(seeds)
        deltas = []
        for seed in seeds:
            old, new = pairs[seed, True], pairs[seed, False]
            assert old["digest"] == new["digest"] and old["final"] == new["final"]
            assert new["api"] <= old["api"] and new["update_api"] <= old["update_api"]
            assert new["requests"] - new["api"] <= old["requests"] - old["api"] + 4
            deltas.append(new["render"] - old["render"])
        assert median(deltas) <= 250, (size, deltas)
        print("residents", size, "paired render deltas, ms:", deltas)
        for old in (True, False):
            for metric in ("first", "render", "settle", "repaint"):
                values = [pairs[seed, old][metric] for seed in seeds]
                print("base" if old else "result", metric, "min/median/max",
                      min(values), median(values), max(values))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, nargs="+", default=[7101, 7102])
    parser.add_argument("--desktop", type=Path, required=True)
    parser.add_argument("--base-server", type=Path, help="also compare with the baseline binary and git revision")
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("Each independent seed should appear once")
    seeds = ["--seeds", *map(str, args.seeds)]
    for command in (["node", "--test", SUITE / "stories.test.mjs"],
                    [sys.executable, SUITE / "negative.py"],
                    [*BROWSER, "fixtures"],
                    [sys.executable, SUITE / "desktop.py", args.desktop.resolve()],
                    [*BROWSER, "smoke", *seeds]):
        subprocess.run(command, cwd=ROOT, check=True)
    if args.base_server:
        subprocess.run([*BROWSER, "compare"], cwd=ROOT, check=True)
        output = subprocess.check_output([*BROWSER, "measure", *seeds,
                                          "--base-server", args.base_server.resolve()],
                                         cwd=ROOT, text=True)
        print(output)
        paired([json.loads(row) for row in output.splitlines() if row.startswith("{")], args.seeds)


if __name__ == "__main__":
    main()
