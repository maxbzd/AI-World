"""Independent black-box replay/fault audit. No writes to the supplied synthetic fixture."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time


def audit(binary, seed_db, repeats):
    with tempfile.TemporaryDirectory() as root:
        target = Path(root) / "copy.db"
        # Do not touch a live world; this exact test fixture is exported by the Rust test.
        with sqlite3.connect(seed_db.resolve().as_uri() + "?mode=ro", uri=True) as src:
            with sqlite3.connect(target) as dst:
                src.backup(dst)
        def run(actor, verb, *extra, request=None, expect=True):
            cli = [binary, "--db", str(target), "--world-id", "audit-159", "--actor", str(actor),
                   "--god", verb, *map(str, extra)]
            p = subprocess.run(cli, text=True, input=json.dumps(request), capture_output=True, timeout=30)
            if expect is not None:
                assert (p.returncode == 0) == expect, (verb, p.returncode, p.stdout, p.stderr)
            return p.returncode, json.loads(p.stdout) if p.stdout.strip() else None

        def menu(actor):
            return run(actor, "menu")[1]

        def query(actor, kind, **fields):
            m = menu(actor)
            return dict(world_id="audit-159", expected_seed=m["seed"], actor=actor,
                        request_id=f'audit-{actor}-{kind}-{m["revision"]}', expected_revision=m["revision"],
                        expected_minute=m["now_minute"], action=dict(kind=kind, **fields))

        def db_state():
            with sqlite3.connect(target) as db:
                data = list(db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))
                meta = list(db.execute("SELECT key,value FROM meta ORDER BY key"))
            return hashlib.sha256(json.dumps([data, meta], ensure_ascii=False).encode()).hexdigest(), len(data)

        initial = menu(3)
        assert initial["seed"] == 159001 and not initial["orders"]
        lot = run(1, "apply", request=query(1, "stock", business=1, product=6,
                                           portions=1, price_minor=12345))[1]["receipt"]["lot"]
        order = run(3, "apply", request=query(3, "order", lot=lot, platform="glovo",
                                               method="pickup", total_minor=12345))[1]["receipt"]["order_id"]
        run(3, "advance", 2)
        offered = menu(3)["orders"][0]
        q = query(3, "pay", order=order, total_minor=offered["total_minor"],
                  ready_minute=offered["ready_if_paid_now"])
        control = db_state()
        # All faults are installed on this temporary simulation copy and removed before retrying.
        for adapter in (
            "BEFORE UPDATE ON meta WHEN NEW.key='food.v1.seal' BEGIN SELECT RAISE(ABORT,'offline'); END",
            "BEFORE UPDATE ON meta WHEN NEW.key='food.v1.seal' BEGIN SELECT RAISE(IGNORE); END",
            "AFTER INSERT ON events WHEN NEW.kind='food_v1' BEGIN DELETE FROM events WHERE seq=NEW.seq; END",
        ):
            with sqlite3.connect(target) as sql:
                sql.execute("CREATE TRIGGER audit_fault " + adapter)
            try:
                rc, receipt = run(3, "apply", request=q, expect=False)
                assert rc and not (receipt or {}).get("accepted")
            finally:
                with sqlite3.connect(target) as sql:
                    sql.execute("DROP TRIGGER audit_fault")
            assert db_state() == control and menu(3)["cash_minor"] == initial["cash_minor"]
            assert menu(1)["stockable"][0]["sales_month"] == 0

        started = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            calls = list(pool.map(lambda _: run(3, "apply", request=q, expect=None), range(repeats)))
        elapsed = time.perf_counter() - started
        replies = [r for _, r in calls if r and r.get("accepted")]
        # Stale/locked callers must explicitly retry. Do not count an error as a replay.
        assert sum(r["reason"] == "applied" for r in replies) == 1
        assert sum(r["amount_minor"] for r in replies) == 12345
        ref, = next(r["event_refs"] for r in replies if r["reason"] == "applied")
        assert all(r["event_refs"] == [ref] for r in replies)
        after = db_state()
        assert after[1] == control[1] + 1 and initial["cash_minor"] - menu(3)["cash_minor"] == 12345
        assert menu(1)["stockable"][0]["sales_month"] == 12345
        retry = run(3, "apply", request=q)[1]
        assert retry["event_refs"] == [ref] and retry["amount_minor"] == retry["cost_minutes"] == 0
        bad = dict(q, action=dict(q["action"], total_minor=12344))
        run(3, "apply", request=bad, expect=False)
        run(6, "apply", request=q, expect=False)
        assert after == db_state()
        print(json.dumps({"seed": initial["seed"], "order": order, "receipt": ref, "atomic_faults": 3,
                          "calls": repeats, "workers": 3, "applied": 1,
                          "parallel_replayed": sum(r["reason"] == "replayed" for r in replies),
                          "parallel_rejected_or_locked": repeats-len(replies), "elapsed_s": round(elapsed, 3),
                          "withdrawn": 12345, "restaurant_sales": 12345, "extra_events": 1,
                          "after_reopened_retry_digest": after[0], "cross_actor_and_changed_total_rejected": True}))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("binary")
    p.add_argument("fixture", type=Path)
    p.add_argument("--repeats", type=int, choices=range(2, 101), default=24)
    a = p.parse_args()
    audit(a.binary, a.fixture, a.repeats)
