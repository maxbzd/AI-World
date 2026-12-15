"""Read a locally generated JSON run; reject incomplete or internally inconsistent panels."""

import argparse
import json
from pathlib import Path
from statistics import mean

from cases import challenge, holdout
from measure import summary
from receipt import outcome


def panels(data):
    meta = data["meta"]
    if meta["dev"] or meta["modes"] not in ("AE", "ABCDE"):
        raise ValueError("requires a complete control, live or replay split")
    rows = data["rows"]
    if outcome(rows) != data["outcome"] or summary(rows) != data["summary"]:
        raise ValueError("outcome or summary drift")
    is_challenge = meta["challenge"]
    cases = list(challenge() if is_challenge else holdout())
    worlds = [] if is_challenge else list(range(49501, 49505))
    result = {k: {} for k in meta["modes"]}
    for r in rows:
        key = r["name"] if "card" in r else r["seed"]
        arm = result[r["mode"]]
        if key in arm:
            raise ValueError("duplicate row")
        arm[key] = r
    for mode, arm in result.items():
        if list(arm) != [case.name for case in cases] + worlds:
            raise ValueError("lost, reordered or extra trials")
        for case in cases:
            row = arm[case.name]
            if (row["seed"], row["card"]) != (case.seed, case.card):
                raise ValueError("wrong card")
            if row["passed"] and not (row["executed"] or row["label"] in {"defer", "decline"}):
                raise ValueError("impossible success")
        for seed in worlds:
            row = arm[seed]
            if len(row["people"]) != 8 or row["days"] != 21:
                raise ValueError("unexpected simulation size")
            if any(not p["alive"] for p in row["people"]):
                raise ValueError("recheck exposure time before using per-head metric")
        if mode in "AE" and any("request" in c for r in arm.values() for c in r["choices"]):
            raise ValueError("unexpected call")
    return result


def gates(stats, mode):
    """Hard necessities, not evidence of better long-run quality."""
    a, x = stats["A"], stats[mode]

    def rate(arm):
        return arm["executed"] / arm["active"] if arm["active"] else 0

    return {
        "single_10pp": x["single"] >= a["single"] + 4,
        "pairs": x["pairs"] >= a["pairs"],
        "executability": x["active"] > 0 and rate(x) >= rate(a),
        "knowledge": x["unknown"] == 0,
        "variety": all(
            now is not None and base is not None and now >= 0.8 * base
            for now, base in zip(x["variety"], a["variety"])
        ),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("result", type=Path)
    args = p.parse_args()
    data = json.loads(args.result.read_text(encoding="utf8"))
    arms = panels(data)
    stats = data["summary"]
    print(data["meta"]["source"], data["outcome"])
    print("Rows: label / minutes / change in kopecks. + means accepted; not a forecast.")
    for key in arms["A"]:
        if isinstance(key, int):
            continue

        def cell(row):
            return f"{row['label']}/{row['minutes']}/{row['cents']}{'+' if row['passed'] else ''}"

        print(key, " ".join(k + "=" + cell(arm[key]) for k, arm in arms.items()))
    if data["meta"]["challenge"]:
        return
    for mode, arm in arms.items():
        s = stats[mode]
        print(
            mode,
            s["single"],
            "/40",
            s["pairs"],
            "/10",
            s["executed"],
            "/",
            s["active"],
            gates(stats, mode),
        )
        worlds = [r for k, r in arm.items() if isinstance(k, int)]
        for field in ("cash", "energy", "mood"):
            print(field, round(mean(p[field] for w in worlds for p in w["people"]), 3))
    if "D" in arms:
        d, e, c = stats["D"], stats["E"], stats["C"]
        print("D extra correct vs E:", d["single"] - e["single"])
        print("D pairs vs E:", d["pairs"] - e["pairs"])
        print(
            "D halves C calls:",
            c["world_cost"]["calls"] > 0
            and 2 * d["world_cost"]["calls"] <= c["world_cost"]["calls"],
        )


if __name__ == "__main__":
    main()
