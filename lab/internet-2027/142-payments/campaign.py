"""Linux controls on the pinned R6 binary and the opt-in example. No external services."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import resource
import sqlite3
import statistics
import subprocess
import tempfile

SEEDS = {"pilot": range(142001, 142005), "holdout": range(142101, 142113),
         "clean": range(142201, 142213)}


def run(*args):
    return subprocess.check_output([str(a) for a in args], text=True).strip()


def events(path):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        return db.execute("SELECT seq, t, kind, subject, payload FROM events ORDER BY seq").fetchall()


def fingerprint(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def examine(rows, result):
    # Oracle: reconstruct every delta independently of Rust's arithmetic.
    records = [r for r in rows if r[2] == "payment"]
    assert len(records) == len(result["trace"]) > 0
    cash = result["before"][:]
    net = []
    source = []
    for (seq, minute, _, subject, text), line in zip(records, result["trace"], strict=True):
        record = json.loads(text)["record"]
        c = record["command"]
        assert subject is None and record["transaction_id"] == records[0][0]
        assert c["expected_revision"] == seq - 1 and c["expected_minute"] == minute
        assert c["world_id"] == result["world_id"] and record["source_refs"] == source
        assert line["reply"]["event_refs"] == [seq] and line["reply"]["cost_minutes"] == 0
        t = c["terms"]
        assert t["payer"] == {"resident": result["payer"]}
        assert t["recipient"] == {"business": result["seller"]} and t["service"] == result["service"]
        assert (t["currency"], t["amount_minor"], t["fee_minor"]) == ("UAH", 12345, 345)
        target = record["refunded_minor"]
        operation = c["kind"]
        if operation == "hold":
            net = [-12345, 0, 0, 12345]
        elif operation == "pay" or "capture" in operation:
            net = [-12345, 12000, 345, 0]
        elif "cancel" in operation:
            net = [0] * 4
        else:
            assert target == operation["refund"]["total_minor"]
            service = 345 - (target * 345 // 12345)
            net = [target - 12345, 12345 - target - service, service, 0]
        assert sum(net) == 0
        next_cash = [b + d for b, d in zip(result["before"], net, strict=True)]
        assert next_cash == line["after"]
        movement = record["movement"]
        assert movement == line["reply"]["movement"]
        assert [movement[k] for k in ("payer", "recipient", "service", "held_minor")] == [
            a - b for a, b in zip(next_cash, cash, strict=True)]
        cash, source = next_cash, [seq]
    assert cash == result["before"]


def one(old, new, seed, raw):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        run(old, d/"old", seed, "old")
        negative = run(old, d/"negative", seed, "negative")
        who = re.search(r"payer=(\d+) delta_seq=11 debit=135795 minutes=110", negative)
        assert who
        ref = run(old, d/"baseline", seed, "off")
        def sample(name, mode):
            result = json.loads(run(new, d/name, seed, mode, d/"old"))
            db = events(d/name)
            assert len(db) == result["events"]
            if mode != "off":
                examine(db, result)
                assert result["payer"] == int(who.group(1))
            return result, db
        off, rows = sample("off", "off")
        assert f"events={len(rows)} digest={off['digest']}" in ref
        assert rows == events(d/"baseline")
        pay, paid = sample("pay", "pay")
        repeat, repeated = sample("repeat", "pay")
        assert paid == repeated and pay["digest"] == repeat["digest"]
        cap, captured = sample("capture", "capture")
        cancel, cancelled = sample("cancel", "cancel")
        if raw:
            raw.write_text(json.dumps({"negative": negative, "off": off, "pay": pay,
                                       "capture": cap, "cancel": cancel}, indent=2) + "\n")
        return dict(seed=seed, payer=pay["payer"], off_rows=len(rows), off_digest=off["digest"],
                    paid_rows=len(paid), paid_sha256=fingerprint(paid), capture_rows=len(captured),
                    cancel_rows=len(cancelled), confirm_us=pay["commit_us"], off_30d_us=off["run_us"],
                    paid_30d_us=pay["run_us"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("batch", choices=SEEDS)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    assert __debug__, "assertions must be enabled"
    if not __debug__:
        raise RuntimeError("Do not use python -O")
    a.output.mkdir(parents=True, exist_ok=True)
    batch = SEEDS[a.batch]
    rows = [one(a.base.resolve(), a.candidate.resolve(), seed,
                a.output / f"{a.batch}.json" if seed == batch.start else None) for seed in batch]
    assert rows
    with (a.output / f"{a.batch}.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(a.batch, "worlds", len(rows), "peak child RSS (KiB)",
          resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, "medians",
          {k: statistics.median(row[k] for row in rows) for k in rows[0] if k.endswith("_us")})


if __name__ == "__main__":
    main()
