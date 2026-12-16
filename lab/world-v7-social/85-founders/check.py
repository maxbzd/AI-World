"""No assertions are based just on the process exit status of a positive run."""
import argparse
import json
import sqlite3
import subprocess
import tempfile
import hashlib
from pathlib import Path
from measure import LAB, digest, rows, run, trace


def validate(binary, db, valid):
    result = subprocess.run([str(binary), str(db), "validate"], capture_output=True, text=True)
    assert (result.returncode == 0) == valid, result
    if not valid:
        assert "panicked" not in result.stderr and "Error:" in result.stderr, result
        return result.stderr.strip().splitlines()[0]


def controls(binary, db):
    original = rows(db)
    changes = {}
    for name in ("amount", "minutes", "account", "world", "stale", "actor", "feature",
                 "evidence", "duplicate", "legacy_income", "arbitrary", "orphan", "gap"):
        with tempfile.TemporaryDirectory() as td:
            test = Path(td) / "damaged.db"
            with sqlite3.connect(db) as src, sqlite3.connect(test) as c:
                src.backup(c)
                seq = 26 if name not in ("world", "actor", "orphan") else 27
                if name in ("actor", "orphan"):
                    seq = next(x[0] for x in trace(original) if x[4] == "read")
                if name == "legacy_income":
                    seq = c.execute("""SELECT seq FROM events WHERE kind='work_monthly'
                        AND subject=1 AND json_extract(payload,'$.work')=1 LIMIT 1""").fetchone()[0]
                item = json.loads(original[seq-1][-1])
                record = item.get("record", {})
                q = record.get("request")
                match name:
                    case "amount": record["amount_minor"] -= 1
                    case "minutes": record["cost_minutes"] = 0
                    case "account": q["actor_account_id"] = 11
                    case "world": q["world_id"] = "neighbour"
                    case "stale": q["expected_revision"] -= 1
                    case "actor": record["actor"] = 8
                    case "feature": q["payload"]["rules"]["capabilities"] = ["no_such_action"]
                    case "evidence": record["observations"] = [seq+1]
                    case "legacy_income": item["income_minor"] = 1
                    case "arbitrary": q["payload"]["rules"]["script"] = "never run"
                    case "orphan": q["payload"]["entry"] = 900
                    case "duplicate":
                        q["expected_revision"] = len(original)
                        c.execute("""INSERT INTO events(t,kind,payload)
                            SELECT value,'product85',? FROM meta WHERE key='now'""",
                            (json.dumps(item),))
                    case "gap": c.execute("DELETE FROM events WHERE seq=?", (seq,))
                if name not in ("duplicate", "gap"):
                    c.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(item),seq))
            changes[name] = validate(binary, test, False)
    c = sqlite3.connect(db)
    c.execute("BEGIN IMMEDIATE")
    c.execute("DELETE FROM events WHERE seq>=26")  # only our disposable test transaction
    c.close()  # no commit
    assert rows(db) == original
    validate(binary, db, True)
    return changes


def common(path, custom):
    # Read a separate published fixture. This is NOT a merged account implementation.
    raw = path.read_bytes()
    case = json.loads(raw)
    assert case["audience"]["links"] == 7 and case["audience"]["unique_known"] == 5
    assert case["public"]["account"]["account_id"] == 11
    assert case["locked"]["account"]["account_id"] == 21
    assert case["public"]["account"]["handle"] == case["locked"]["account"]["handle"]
    assert [p["post_id"] for p in case["public"]["posts"]] == [101]
    assert [p["post_id"] for p in case["approved"]["posts"]] == [102,101]
    assert case["after_revocation"]["link"] is None
    fx = case["fixture_83_89"]
    assert fx["likes_after_unlike"] == 0 and fx["reply_502"][1] == 501
    assert fx["share"]["received_text"] is None
    systems = {a["service_key"]:a for a in case["apps"]}
    assert systems["instagram"]["app_id"] != systems["threads"]["app_id"]
    assert custom["name"] == systems["threads"]["name"]
    assert custom["service_key"] not in systems
    assert all(custom["app_id"] != a["app_id"] for a in systems.values())
    return hashlib.sha256(raw).hexdigest()


def exercise(examples, stock, accounts, holdout):
    binary = examples / "founders85"
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        evidence = {}
        for seed in (85000,85009):
            a,b = folder/f"stock{seed}.db",folder/f"off{seed}.db"
            ref = run(stock, a, seed)
            off = run(examples/"stock85", b, seed)
            assert ref == off and rows(a) == rows(b)
            validate(binary, a, True)
            evidence["off_"+str(seed)] = dict(ref, journal=digest(rows(a)))
        db = folder/"manual.db"
        result = run(binary, db, "manual", 85205 if holdout else 85021, LAB/"products.json")
        evidence["demo"] = result
        original = rows(db)
        assert len(original) == result["revision"]
        assert len(rows(folder/"manual.source.db")) == result["base_revision"]
        assert not any(k=="product85" for _,_,k,_,_ in rows(folder/"manual.source.db"))
        evidence["demo_sha256"] = digest(original)
        evidence["trace"] = trace(original)
        evidence["rejected_mutations"] = controls(binary, db)
        custom = run(binary, folder/"extra.db", "compose", 85206 if holdout else 85023, LAB/"new.json")
        assert set(custom["capabilities"])=={"budget","booking"}
        assert custom["version"]==1 and custom["status"]=="live"
        evidence["new"] = custom
        if accounts:
            evidence["separate_fixture_sha256"] = common(accounts,custom)
        for i,wrong in enumerate(({"capabilities":[]},{"capabilities":["execute_text"]},
                                  {"lifetime_minutes":10},{"charge":1},{"audience":"anyone"})):
            spec=json.loads((LAB/"new.json").read_text())
            spec["rules"].update(wrong)
            data=folder/f"bad{i}.json"
            data.write_text(json.dumps(spec))
            p=subprocess.run([binary,folder/f"bad{i}.db","compose","85022",data],
                             text=True,capture_output=True)
            assert p.returncode!=0 and "panicked" not in p.stderr and "Error:" in p.stderr,p
        evidence["rejected_specs"]=5
        print(json.dumps(evidence,indent=2,ensure_ascii=False))


if __name__=="__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("examples",type=Path)
    ap.add_argument("stock",type=Path)
    ap.add_argument("--accounts",type=Path)
    ap.add_argument("--fresh",action="store_true")
    args=ap.parse_args()
    exercise(args.examples,args.stock,args.accounts,args.fresh)
