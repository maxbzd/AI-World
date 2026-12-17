"""Post-hoc diagnostic of 111015 only, against both already recorded journal hashes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from run import ENV, events, journal_hash


def probe(binary, samples):
    world = json.loads((samples / "111015.json").read_text())
    lines = (samples / "holdouts.runs.jsonl").read_text().splitlines()
    frozen = next(r for r in map(json.loads, lines) if r["seed"] == world["seed"])
    writers = world["actors"]["staff"][:4]
    assert writers == [1, 3, 4, 5]
    commands = [dict(p["record"]["request"], world_id="probe-111015")
                for _, _, kind, _, p in world["records"] if kind == "press_v1"]
    assert len(commands) == 33
    out = {"seed": world["seed"]}
    with tempfile.TemporaryDirectory() as d:
        for arm in ["BASE", "ON"]:
            path = Path(d) / f"{arm}.db"
            body = json.dumps(commands if arm == "ON" else []).encode()
            response = subprocess.run([str(binary), str(path)], input=body, env=ENV,
                                      stdout=subprocess.PIPE, check=True)
            balances = json.loads(response.stdout)
            assert [b[0] for b in balances] == writers
            rows = events(path)
            journal = journal_hash(rows)
            assert journal == frozen[arm]["journal"], (arm, journal, frozen[arm]["journal"])
            assert sum(b[1] for b in balances) == frozen[arm]["staff_wallet_minor"]
            transfers, money = [], 0
            for seq, t, kind, subject, p in rows:
                for rec in [p, *p.get("actions", [])]:
                    for who, change in rec.get("effects", []):
                        if who in writers and change["type"] == "deposit_move":
                            transfers.append([seq, t, who, change["amount_minor"]])
                        if who in writers and change["type"] == "cash":
                            money += change["amount"]
            assert money == frozen[arm]["staff_delta_cash_minor"]
            for who, wallet, deposit in balances:
                assert deposit == sum(x[3] for x in transfers if x[2] == who)
            out[arm] = {"journal": journal, "id_wallet_deposit": balances,
                        "seq_minute_actor_deposit": transfers, "cash_deltas": money}
    def liquid(arm):
        return sum(wallet + deposit for _, wallet, deposit in out[arm]["id_wallet_deposit"])
    assert liquid("ON") - liquid("BASE") == out["ON"]["cash_deltas"] - out["BASE"]["cash_deltas"]
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("do not use -O")
    probe(Path(sys.argv[1]).resolve(), Path(__file__).with_name("samples"))
