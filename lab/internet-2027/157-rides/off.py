"""Normal R6 scheduler while experiments are OFF. Synthetic files only."""
from pathlib import Path
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile

args = argparse.ArgumentParser()
args.add_argument("--target", type=Path, default=Path(os.environ.get("CARGO_TARGET_DIR", "target")) / "debug")
target = args.parse_args().target.resolve()
cli = target / "aiworld-rides"
r6 = target / "aiworld"
lab = target / "examples/rides157"
env = dict(os.environ, AIWORLD_SOCIAL="OFF")
env.pop("AIWORLD_RIDES", None)


def call(*cmd, on=False, fail=False):
    p = subprocess.run(list(map(str, cmd)), text=True, capture_output=True,
                       env=dict(env, AIWORLD_RIDES="1") if on else env)
    assert (p.returncode == 1) if fail else (p.returncode == 0), (p.returncode, p.stderr)
    if cmd[0] == r6:
        return
    payload = json.loads(p.stderr if fail else p.stdout)
    if fail:
        assert payload["accepted"] is False
        return payload["reason"]
    return payload


for seed in [157041, 157042, 157043]:
    with tempfile.TemporaryDirectory(prefix="ride-off-") as tmp:
        save = Path(tmp) / "city.sim"
        call(r6, "new", "--db", save, "--seed", seed, "--residents", 72)
        setup = call(lab, "setup", save, "Bolt" if seed % 2 == 0 else "Uber", on=True)
        a = setup["actors"]
        actor = a["rider"]
        get = [cli, "--db", save]
        quote = call(*get, "quote", actor, json.dumps(a["route"]))
        q = quote["quote"]
        body = {"actor": actor, "stamp": quote["stamp"], "request_id": "test",
                "action": {"kind": "book", "max_minor": q["amount_minor"], "quote": q}}
        write = get + ["god", actor, json.dumps(body)]
        assert "выключены" in call(*write, fail=True)
        ack = call(*write, on=True)
        call(r6, "run", "--db", save, "--mind", "mock", "--days", 1)  # no rides env
        status = call(*get, "status")
        assert not status["pending"]
        (seq, at, result), = status["arrivals"]
        assert at == q["arrival"] and result["ride"] == ack["event_refs"][0]
        assert result["outcome"] == "paid" and result["amount_minor"] == q["amount_minor"]
        assert call(*write, on=True)["event_refs"] == ack["event_refs"]
        assert call(*get, "status") == status
        bad = Path(tmp) / "bad.sim"
        failures = 0
        for sql in [
            "UPDATE events SET payload=json_set(payload,'$.entry.result.ride',1) WHERE seq=?",
            "UPDATE events SET payload=json_set(payload,'$.entry.result.late_minutes',0) WHERE seq=?",
            "UPDATE events SET payload=json_set(payload,'$.entry.result.amount_minor',0) WHERE seq=?",
            "UPDATE events SET payload=json_set(payload,'$.entry.result.fee_minor',0) WHERE seq=?",
            "UPDATE events SET payload=json_set(payload,'$.entry.result.outcome','unpaid') WHERE seq=?",
            "UPDATE events SET subject=1 WHERE seq=?",
            "UPDATE events SET kind='effects' WHERE seq=?",
            "UPDATE events SET t=t+1 WHERE seq=?",
            "DELETE FROM events WHERE seq=?",
            "INSERT INTO events(t,kind,subject,payload) SELECT t,kind,subject,payload FROM events WHERE seq=?",
        ]:
            shutil.copyfile(save, bad)
            c = sqlite3.connect(bad)
            assert c.execute(sql, [seq]).rowcount == 1
            c.commit()
            c.close()
            call(cli, "--db", bad, "status", fail=True)
            failures += 1
        assert call(*get, "status") == status
        print(json.dumps({"seed": seed, "arrival_while_off": [seq, at, result],
                          "tamper_rejections": failures, "revision_after_retry": status["stamp"]["expected_revision"]}),
              flush=True)
