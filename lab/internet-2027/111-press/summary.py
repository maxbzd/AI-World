"""Recheck every exported case and compare the six untouched R6 seeds."""
import json
from pathlib import Path
from collections import Counter
import statistics
import sys

from audit import audit, controls, compare


def verify(path):
    by_seed = {}
    for file in sorted(path.glob("*.runs.jsonl")):
        for line in file.read_text().splitlines():
            row = json.loads(line)
            seed = row["seed"]
            assert seed not in by_seed
            trace = json.loads((path / f"{seed}.json").read_text())
            assert trace["seed"] == seed
            audit(trace)
            assert controls(trace) == 10
            assert compare(trace["front"]) == row["alternatives"]
            assert row["quiet_openings"] == len(trace["quiet"]["groups"])
            assert row["ambient"]["press"] == 0
            assert row["ON"]["events"] == trace["quiet"]["revision"]
            assert row["ON"]["press_min"] == sum(w[2] for w in trace["work"]) == 125
            assert row["BASE"]["press_min"] == 0
            for k in ("journal", "digest", "events", "staff_wallet_minor", "staff_delta_cash_minor",
                      "other_leisure_min", "meetings_attended", "refused", "press_min"):
                assert row["BASE"][k] == row["AA"][k] == row["OFF"][k], (seed, k)
                if k != "digest":  # recording host-bound keys changes the unnormalised fingerprint
                    assert row["ON"][k] == row["REPEAT"][k], (seed, k)
            if seed != 111001:
                for maps, total in [("cash_by_action_minor", "staff_delta_cash_minor"),
                                    ("leisure_by_activity_min", "other_leisure_min"),
                                    ("refusals_by_action","refused")]:
                    for arm in ["BASE", "AA", "OFF", "ON", "REPEAT"]:
                        assert sum(row[arm][maps].values()) == row[arm][total]
                    assert row["BASE"][maps] == row["AA"][maps] == row["OFF"][maps]
                    assert row["ON"][maps] == row["REPEAT"][maps]
            by_seed[seed] = row
    assert set(by_seed) == {111001,111002,*range(111011,111017)}
    return [by_seed[n] for n in sorted(by_seed)]


def describe(rows):
    print("seeds", [r["seed"] for r in rows])
    print("ordinary week", {k:sum(r["ambient"][k] for r in rows)
                            for k in ("events","openings","press")})
    print("openings in final seven days", [r["quiet_openings"] for r in rows])
    for arm in ["BASE","AA","OFF","ON","REPEAT"]:
        output = {}
        for k in ("events","staff_wallet_minor","staff_delta_cash_minor","other_leisure_min",
                  "press_min","meetings_attended","refused"):
            output[k] = sum(r[arm][k] for r in rows)
        for k in ("elapsed_ms","peak_kib","diagnostics_ms"):
            if k in rows[0][arm]:
                output[k+"_median"] = round(statistics.median(r[arm][k] for r in rows),2)
                output[k+"_max"] = round(max(r[arm][k] for r in rows),2)
        print(arm, json.dumps(output))
    if rows[0]["seed"] == 111011:
        for field in ("cash_by_action_minor", "leisure_by_activity_min", "refusals_by_action"):
            delta = Counter()
            for row in rows:
                delta.update(row["ON"][field])
                delta.subtract(row["BASE"][field])
            print("ON-BASE", field, {k:v for k,v in delta.items() if v})
    for k in ("elapsed_ms","staff_wallet_minor","other_leisure_min","meetings_attended","refused"):
        print("ON-BASE", k, [round(r["ON"][k] - r["BASE"][k], 2) for r in rows])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("do not use -O")
    rows = verify(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("samples"))
    print("8 traces checked; 80/80 edited trace probes rejected")
    describe(rows[:2])
    describe(rows[2:])
