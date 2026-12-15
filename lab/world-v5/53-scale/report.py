"""Recheck paired engine logs. Do not pool unrelated shots, startup samples or worlds."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from math import ceil
from pathlib import Path
from statistics import median

from desktop import check
from measure import BASE, MIB, compatible


def percentiles(samples):
    samples = sorted(samples)
    check(len(samples) >= 20, "too few samples for p95")
    return (samples[ceil(p * len(samples) / 100) - 1] for p in (50, 95))


def read(files):
    found = defaultdict(list)
    seals = set()
    for file in files:
        current = []
        for line in file.read_text().splitlines():
            row = json.loads(line)
            if "start" in row:
                check(not current, "incomplete previous trial")
                check(row["base"] == BASE, "wrong base")
                current.append(row)
            elif "checkpoint" in row:
                check(row["status"] == 0, "failed process")
                check((row["checkpoint"], row["reopen"]) == {1: (31, False), 2: (0, True)}[len(current)],
                      "incomplete run/reopen")
                current.append(row)
            elif "create_us" in row:
                check(len(current) == 3, "missing resource/replay record")
                n, seed = key = (row["n"], row["seed"])
                check(key not in seals, "extra trial")
                for c in current:
                    check((c["n"], c["seed"], c.get("start", c.get("variant"))) == (*key, row["variant"]),
                          "mispaired checkpoint")
                check(len(row["scan_ns"]) == 20 and len(row["save_ns"]) == len(row["cumulative_us"]) == 31,
                      "incomplete sample")
                check([s["now"] for s in row["states"]] == [0, 1440, 10080, 44640], "missing clock")
                check(row["states"][0]["population"] == row["states"][0]["portraits"] == n, "bad roster")
                check(sum(row["proof"]["counts"].values()) == row["states"][-1]["events"], "bad count")
                check(row["timers_ns"]["save"] == sum(row["save_ns"]), "save timer")
                if found[key]:
                    compatible(found[key][0], row)
                found[key].append(row)
                current.clear()
            elif "verified" in row:
                key = (row["n"], row["seed"])
                check(key not in seals and len(found[key]) >= 2 and not current, "incomplete group")
                seals.add(key)
                check([r["variant"] for r in found[key]] == row["verified"],
                      "variant order")
            else:
                check("estimate_3000" in row, "unexpected log row")
        check(not current, "partial file")
    check(found and seals == found.keys(), "missing verification record")
    return found


def stats(variant, rows):
    day = []
    for r in rows:
        c = r["cumulative_us"]
        day.extend(y - x for x, y in zip([0, *c], c))
    def mid(key, div, i=None):
        return median((r[key] if i is None else r[key][i]) / div for r in rows)
    def quant(samples, div):
        return "/".join(f"{x / div:.3f}" for x in percentiles(samples))
    month = mid("cumulative_us", 1e6, -1)
    return {
        "variant": variant, "create_ms": mid("create_us", 1000),
        "first_ms": mid("cumulative_us", 1000, 0), "week_s": mid("cumulative_us", 1e6, 6),
        "month_s": month, "days_s": 31 / month,
        "day_ms": quant(day, 1e3),
        "save_ms": quant([s for r in rows for s in r["save_ns"]], 1e6),
        "open_ms": mid("open_us", 1000),
        "scan_us": quant([s for r in rows for s in r["scan_ns"]], 1e3),
        "live_MiB": max(r["live_kib"] for r in rows) / 1024,
        "open_MiB": max(r["open_kib"] for r in rows) / 1024,
        "db_MiB": mid("file_bytes", MIB), "wal_total_MiB": max(r["peak_bytes"] for r in rows) / MIB,
    }


def report(found, candidate, holdout=False):
    ratios = {}
    sizes = sorted({n for n, _ in found})
    if holdout:
        expected = {(n, seed) for n in (150, 500, 1000, 3000) for seed in (53011, 53012, 53013)}
        check(found.keys() == expected, "need all twelve holdout pairs")
    for n in sizes:
        variants = defaultdict(list)
        for (size, seed), pair in found.items():
            if size != n:
                continue
            names = [r["variant"] for r in pair]
            expected = ["a", candidate] if seed % 2 else [candidate, "a"]
            check(names == expected, f"expected {expected}, got {names}")
            for r in pair:
                variants[r["variant"]].append(r)
        a, b = variants["a"], variants[candidate]
        x, y = stats("a", a), stats(candidate, b)
        if n == sizes[0]:
            print("n", *x)
        for row in (x, y):
            print(n, *(f"{v:.3f}" if isinstance(v, float) else v for v in row.values()))
        ratio = y["month_s"] / x["month_s"]
        peak = max(max(r["live_kib"], r["open_kib"]) / max(q["live_kib"], q["open_kib"])
                   for q, r in zip(a, b))
        ratios[n] = (ratio, peak)
        print(f"  median delta {ratio - 1:+.2%}; worst paired RSS delta {peak - 1:+.2%}")
        for left, right in zip(a, b):
            one, two = left["cumulative_us"][-1], right["cumulative_us"][-1]
            print(" ", left["seed"], one, two, f"{two / one - 1:+.2%}",
                  "events", left["states"][-1]["events"], "actions", left["proof"]["counts"]["action_resolved"])
    if holdout:
        passed = (ratios[3000][0] <= .95 and ratios[1000][0] <= 1.05
                  and max(mem for _, mem in ratios.values()) <= 1.1)
        print("Holdout thresholds:", "PASS" if passed else "FAIL")


if __name__ == "__main__":
    cli = ArgumentParser()
    cli.add_argument("files", type=Path, nargs="+")
    cli.add_argument("--candidate", choices=["b", "c"], default="b")
    cli.add_argument("--holdout", action="store_true", help="require the complete preregistered series")
    cli.add_argument("--verify-only", action="store_true", help="allow pilot A/A and multiple variants")
    args = cli.parse_args()
    data = read(args.files)
    if args.verify_only:
        check(not args.holdout, "cannot skip holdout validation")
        print(len(data), "groups with identical proofs")
    else:
        report(data, args.candidate, args.holdout)
