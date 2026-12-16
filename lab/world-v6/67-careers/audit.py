"""Independent reader for careers67 JSONL. No simulator imports or expected seed outcomes."""
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta


def audit(row):
    used, seen, reserved = set(), set(), {}
    thresholds, delivered = {}, {}
    paid = Counter()
    held = returned = 0
    last = 0
    for e in row["trace"]:
        i, step, actor = e["order"], e["action"], e["actor"]
        buyer, worker = e["client"], e["worker"]
        when = datetime.fromisoformat(e["at"])
        assert buyer != worker and actor in (buyer, worker)
        assert last < e["event"] <= row["events"]
        last = e["event"]
        if step == "offer":
            sample = e["portfolio"]
            date = datetime.fromisoformat(sample["at"])
            key = (worker, sample["event"])
            assert i not in seen and key not in used
            assert sample["event"] < last and when - timedelta(days=90) <= date < when
            assert not any(x in parties[:2] for x in (buyer, worker)
                           for parties in reserved.values())
            fee = -e["delta"][0]
            assert actor == buyer and fee > 0 and e["delta"] == [-fee, 0]
            assert e["before"][0] - fee >= 200_000
            # Verify the price and acceptance rule actually shown in the diary.
            assert fee % 100 == 0 and f"резерв {fee // 100} ₴." in e["note"]
            match = re.search(r"порог (\d+)/100", e["note"])
            assert match and 0 <= int(match[1]) <= 100
            thresholds[i] = (e["field"], int(match[1]))
            held += fee
            seen.add(i)
            used.add(key)
        else:
            b, p, fee, phase, at = reserved.pop(i)
            assert (b, p) == (buyer, worker)
            assert at < when <= at + timedelta(days=21)
            field, target = thresholds[i]
            assert field == e["field"]
            if step == "refund":
                if "Качество ниже" in e["note"]:
                    assert delivered[i] < target
                assert e["delta"] == [fee, 0]
                returned += fee
                continue
            assert when < at + timedelta(days=21)
            assert {"offer": "agree", "agree": "deliver", "deliver": "pay"}[phase] == step
            if step == "deliver":
                match = re.search(r"Качество (\d+)/100, нужно (\d+)", e["note"])
                assert match and int(match[2]) == target and 0 <= int(match[1]) <= 100
                delivered[i] = int(match[1])
            if step == "pay":
                assert delivered[i] >= target
                assert f"Качество {delivered[i]} ≥ {target}" in e["note"]
                assert actor == buyer and e["delta"] == [0, fee]
                paid[str(worker)] += fee
                continue
            assert actor == worker and e["delta"] == [0, 0]
        reserved[i] = (buyer, worker, fee, step, when)
    assert dict(paid) == row["paid_minor"]
    remainder = sum(x[2] for x in reserved.values())
    assert row["escrow"] == [held, sum(paid.values()), returned, remainder]
    assert held == sum(paid.values()) + returned + remainder
    assert row["stages"] == dict(Counter(x["action"] for x in row["trace"]))
    assert not row["steps"][1] and not row["creative_steps"][1]


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run without python -O")
    rows = [json.loads(line) for line in sys.stdin]
    assert rows
    for row in rows:
        audit(row)
    print(f"Verified {len(rows)} runs, {sum(len(r['trace']) for r in rows)} commission events")
