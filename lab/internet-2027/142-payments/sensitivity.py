"""Deliberate corruptions of an exported synthetic trace. No database writes."""
from copy import deepcopy
import json
from pathlib import Path
from campaign import examine


def check(records, proof):
    examine([(r["seq"], r["minute"], r["kind"], r["subject"], json.dumps(r["payload"]))
             for r in records], proof)


def main():
    if not __debug__:
        raise RuntimeError("Do not use python -O")
    folder = Path(__file__).parent / "measured"
    raw = json.loads((folder / "pilot.events.json").read_text())["events"]
    proof = json.loads((folder / "pilot.json").read_text())["capture"]
    check(raw, proof)
    for name in ("wrong split", "one unit missing", "false source", "second refund"):
        rows = deepcopy(raw)
        mutated = deepcopy(proof)
        if name == "wrong split":
            m = rows[1]["payload"]["record"]["movement"]
            m["recipient"] -= 1
            m["service"] += 1
            # The returned receipt was forged as well; the expected split
            # still disagrees even though the sum is unchanged.
            mutated["trace"][1]["reply"]["movement"] = m.copy()
            mutated["trace"][1]["after"][1] -= 1
            mutated["trace"][1]["after"][2] += 1
        elif name == "one unit missing":
            rows[2]["payload"]["record"]["movement"]["recipient"] -= 1
        elif name == "false source":
            rows[3]["payload"]["record"]["source_refs"] = [1]
        else:
            rows.append(rows[-1])
        try:
            check(rows, mutated)
        except AssertionError:
            print("rejected:", name)
        else:
            raise RuntimeError(f"undetected: {name}")


if __name__ == "__main__":
    main()
