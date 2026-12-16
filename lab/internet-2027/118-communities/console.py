"""Exercise the actual local owner CLI, one process per interaction."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def trial(base, current, folder, seed):
    source = folder / "stock.db"
    db = folder / "copy.db"
    subprocess.run([base, "new", "--seed", str(seed), "--residents", "96",
                    "--db", source], check=True, stdout=subprocess.DEVNULL)

    def cli(*args, packet=None, fail=False):
        cmd = [current, "communities", "--db", db, *map(str, args)]
        r = subprocess.run(cmd, text=True, input=json.dumps(packet), capture_output=True)
        assert (r.returncode != 0) == fail, (r.stdout, r.stderr)
        return json.loads(r.stdout)

    def read(person):
        return cli("--god", person)

    def send(actor, kind, target=None, denied=False, **payload):
        snap = read(actor)
        packet = {k: snap[k] for k in ("world_id", "now_minute")}
        packet.update(expected_revision=snap["revision"], actor=actor,
                      request_id=f"cli:{snap['revision']}", target=target,
                      action={"kind": kind, "payload": payload})
        receipt = cli("--god", actor, "--send", packet=packet, fail=denied)
        assert receipt["accepted"] != denied and receipt["amount_minor"] == 0
        if denied:
            assert not receipt["event_refs"] and receipt["cost_minutes"] == 0
            assert read(actor) == snap
            return None
        assert receipt == cli("--god", actor, "--send", packet=packet)
        return receipt["event_refs"][0]

    with sqlite3.connect(source) as origin, sqlite3.connect(db) as copy:
        origin.backup(copy)
        old = list(origin.execute("select * from events order by seq"))
        ids = [e["id"] for *_, s in old if (e := json.loads(s))["type"] == "born"
               and e["born"] < -20*365*1440 and not e["real"]]
        assert cli() is None
        assert old == list(copy.execute("select * from events order by seq"))
    p, q = ids[:2]
    assert cli("--enable")["clubs"] == {}
    c = send(p, "found", channel="Вечерний клуб", local=False)
    send(p, "invite", c, person=q)
    send(q, "join", c, accept=True)
    send(q, "draft", c, text="нет полномочий", denied=True)
    send(p, "voice", c, person=q, on=True)
    m = send(p, "schedule", c, start=1200, minutes=30, title="Закрытая тема", voice=True)
    send(p, "ask", c, meeting=m, person=q)
    send(q, "respond", c, meeting=m, answer="later")
    assert "Закрытая тема" not in json.dumps(cli(), ensure_ascii=False)
    cli("--step-to", 75)
    own = read(q)["clubs"][str(c)]
    assert own["events"][str(m)]["answer"] == "later"
    send(q, "respond", c, meeting=m, answer="yes")
    send(p, "voice", c, person=q, on=False)
    assert "Закрытая тема" not in json.dumps(read(q), ensure_ascii=False)
    send(q, "respond", c, meeting=m, answer="yes", denied=True)
    cli("--step-to", 1200)
    after = read(p)["clubs"][str(c)]["events"][str(m)]
    assert after["attendance"] == 0
    assert cli("--disable") is None and cli() is None
    with sqlite3.connect(source) as origin:
        assert list(origin.execute("select * from events order by seq")) == old
    return {"seed": seed, "legacy_rows": len(old), "source_seq": after["source_seq"],
            "withdrawn_attendance": after["attendance"], "disabled": True}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("base")
    p.add_argument("current")
    p.add_argument("seed", type=int)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(trial(args.base, args.current, Path(tmp), args.seed)))
