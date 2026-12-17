"""Only fresh, local, fictional databases. Linux measurement via wait4."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def command(*argv, cwd=None, deny=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD")}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter()
        p = subprocess.Popen(argv, stdout=out, stderr=err, env=env, cwd=cwd)
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        ms = round((time.perf_counter() - start) * 1000, 2)
        out.seek(0)
        err.seek(0)
        body = out.read()
        if deny:
            assert p.returncode == 1 and not body and 'Снимок не создан'.encode() in err.read(), argv
        elif p.returncode:
            raise RuntimeError((argv, p.returncode, err.read().decode()[-1200:]))
        return body, {"ms": ms, "rss_kib": usage.ru_maxrss}


def rows(path):
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as c:
        return list(c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def event_digest(path):
    items = rows(path)
    return {"count": len(items), "sha256": sha256(json.dumps(items).encode()).hexdigest()}


def alter(original, out, case, proof):
    shutil.copyfile(original, out)
    with sqlite3.connect(out) as c:
        if case == 'gap':
            c.execute("DELETE FROM events WHERE seq=?", (proof["found"][0]["source_seq"],))
        elif case == 'tail':
            c.execute("DELETE FROM events WHERE seq=?", (proof["revision"],))
        elif case == 'person':
            seq, raw = c.execute("SELECT seq,payload FROM events WHERE kind='born' LIMIT 1").fetchone()
            who = json.loads(raw)
            who["real"] = True
            c.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(who), seq))
        elif case == 'count':
            c.execute("DELETE FROM meta WHERE key='sources112.receipts'")
        else:
            seq = proof["reads"][0]
            raw, = c.execute("SELECT payload FROM events WHERE seq=?", (seq,)).fetchone()
            effect = json.loads(raw)
            receipt = effect["effects"][0][1]["record"]
            target = receipt["command"]["target"]
            assert target == proof["found"][0]
            if case == 'other':
                receipt["command"]["target"] = proof["found"][1]
            elif case == 'future':
                target['version'] += 1
            elif case == 'later':
                target['at_minute'] = proof["minutes"] + 1
            elif case == 'foreign':
                target['world_id'] += '-other'
            else:
                raise ValueError(case)
            c.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(effect), seq))
        assert c.total_changes == 1


def experiment(a, seed):
    dest = a.output / str(seed)
    dest.mkdir()
    def launch(binary, filename, key):
        path = dest / filename
        command(binary, "new", "--seed", str(seed), "--residents", "32", "--db", path, cwd=a.work)
        _, cost = command(binary, "run", "--days", "7", "--mind", "mock",
                          "--parallel", "0", "--db", path, cwd=a.work)
        return key, {"journal": event_digest(path), **cost}
    # Alternate order across seeds. A/A includes two independent CLI processes.
    order = [(a.stock, 'base.db', 'stock'), (a.candidate, 'off.db', 'off')]
    if seed % 2:
        order.reverse()
    off = dict(launch(*args) for args in order + [(a.candidate, 'again.db', 'repeat')])
    assert off['stock']['journal'] == off['off']['journal'] == off['repeat']['journal']
    legacy = dest / 'base.db'
    unchanged = checksum(legacy)
    stock, t = command(a.base_reader, legacy)
    off_stock, t2 = command(a.reader, legacy)
    assert checksum(legacy) == unchanged
    (dest/'base.json').write_bytes(stock)
    def public_text(b):
        return [(p["target"]["id"], p["target"]["source_seq"], p["text"]) for p in json.loads(b)["posts"]]
    assert public_text(stock) == public_text(off_stock)
    off['legacy'] = {"posts":len(public_text(stock)),"base":t,"joint":t2}
    flow, elapsed = command(a.driver, str(seed), dest / "A", cwd=a.work)
    repeat, elapsed2 = command(a.driver, str(seed), dest / "B", cwd=a.work)
    assert flow == repeat
    proof = json.loads(flow)
    for variant in ("world.db","unread.db","empty.db"):
        assert rows(dest/"A"/variant) == rows(dest/"B"/variant)
    db = dest / "A/world.db"
    before = checksum(db)
    target = ["--owner-reader", str(proof["reader"])]
    inspector = {}
    for name, path, extra in [("owner",db,target), ("public",db,[]),
                              ("unread",dest/"A/unread.db",target),
                              ("empty",dest/"A/empty.db",target),
                              ("none",db,["--owner-reader","21"])]:
        data, metrics = command(a.reader, path, *extra)
        (dest / (name + '.json')).write_bytes(data)
        inspector[name] = {"bytes":len(data), **metrics}
    assert checksum(db) == before
    owner = json.loads((dest/'owner.json').read_bytes())
    public = json.loads((dest/'public.json').read_bytes())
    assert "personal" not in public and public["posts"] == owner["posts"]
    assert all(x["actor"] == proof["reader"] for x in owner["personal"]["actions"])
    assert not json.loads((dest/'none.json').read_bytes())["personal"]["actions"]
    assert len(owner["personal"]["actions"]) == 5
    assert owner["personal"]["actions"][-1]["followed"] == proof["subject"]
    assert owner["personal"]["actions"][-1]["opinion"] == proof["after"]
    assert owner["personal"]["actions"][2]["opinion"] == proof["before"]
    command(a.base_reader, db, *target, deny=True)  # unsupported receipt; never silently downgrade
    command(a.reader, db, "--owner-reader", "999999", deny=True)
    controls = ["gap", "tail", "other", "future", "later", "foreign", "person", "count"]
    for case in controls:
        bad = dest / (case + ".db")
        alter(db, bad, case, proof)
        command(a.reader, bad, *target, deny=True)
    assert checksum(db) == before
    test, _ = command("node", HERE/"verify.mjs", dest)
    return {"seed":seed, "off":off, "experiment":proof, "cost":[elapsed,elapsed2],
            "inspector":inspector,"sql_rejections":controls,"browser_model":json.loads(test),
            "journal":event_digest(db),"db_unchanged":True}


def main():
    if not __debug__:
        raise RuntimeError("Do not disable assertions")
    p = argparse.ArgumentParser()
    for name in ["work","stock","candidate","reader","base-reader","driver","output"]:
        p.add_argument("--"+name, type=lambda value:Path(value).resolve(), required=True)
    p.add_argument("--phase", choices=["pilot","holdout"], required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True)
    seeds = range(115001,115004) if a.phase == "pilot" else range(115501,115507)
    with (a.output/"runs.jsonl").open("x") as f:
        for seed in seeds:
            row = experiment(a,seed)
            print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
            print(seed, row["off"]["stock"]["journal"]["count"], row["journal"]["count"], flush=True)


if __name__ == "__main__":
    main()
