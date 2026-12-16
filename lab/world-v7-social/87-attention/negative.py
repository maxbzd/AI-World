"""Adversarial replay checks on a temporary, synthetic database only."""
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from experiment import BIN, journal, run


def reject(cmd, why):
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
    message = result.stderr.decode()
    if result.returncode == 0 or why not in message:
        raise AssertionError((cmd, result.returncode, message))
    print("rejected:", why)


def main():
    if not __debug__:
        raise RuntimeError("Checks require assertions")
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp)/"test.db"
        args = [BIN / "attention87",db,"87000","C"]
        out1 = subprocess.check_output(args + ["first"])
        original = journal(db)
        reject(args + ["first"], "requires a fresh disposable path")
        reject([*args[:2],"87001","C","resume"], "wrong checkpoint")
        reject([*args[:3],"D","resume"], "wrong checkpoint")
        assert journal(db) == original
        out2 = subprocess.check_output(args + ["resume"])
        expected, decisions = run(87000, "C")
        assert expected == journal(db) and decisions == list(map(json.loads, (out1+out2).splitlines()))
        reject(args + ["resume"],"wrong world/day")
        assert expected == journal(db)
        seq, payload = next((seq,json.loads(data)) for seq,_,_,_,data in expected
                            if '"follow_origin":{' in data)
        payload["actions"][0]["follow_origin"]["post"] += 100000
        with sqlite3.connect(db) as conn:
            conn.execute("update events set payload=? where seq=?", (json.dumps(payload),seq))
        conn.close()
        reject([BIN / "social80",db,"validate"], "Не подтверждён источник подписки")
        print("source tamper at", seq)


if __name__=="__main__":
    main()
