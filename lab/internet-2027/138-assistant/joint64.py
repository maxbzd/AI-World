"""After a verified batch, audit the actual actor's deltas using #64 unchanged."""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]) / "lab/world-v6/64-decisions"))
from ledger import deltas, require

root = Path(sys.argv[2])
tasks = [json.loads(s) for s in (root / "weeks.jsonl").read_text().splitlines()]
n, attempts, performed = 0, 0, 0
for trial in tasks:
    seed, arm, actor = trial["seed"], trial["variant"], trial["actor"]
    if arm not in ("queue", "decline"):
        continue
    with sqlite3.connect(f"file:{root}/{seed}-{arm}.db?mode=ro", uri=True) as conn:
        def event(seq):
            raw, who = conn.execute("SELECT payload,subject FROM events WHERE seq=?", (seq,)).fetchone()
            require(who == actor, "wrong resident")
            return json.loads(raw)
        read = event(trial["receipt"])
        require(read["type"] == "effects", "wrong read")
        require(not any(deltas([read], actor).values()), "credit from advice")
        n += 1
        if arm == "queue":
            turn, = trial["turn"]
            fact = event(turn["seq"])
            require(fact["type"] == "action_resolved", "missing Judge")
            d = deltas(fact["actions"], actor)
            require(d["money"] == 0 and d["learning"] == (turn["change"] or 0), "ledger mismatch")
            attempts += 1
            performed += int(turn["performed"])
    conn.close()
require(n and n == 2*attempts and performed, "empty/partial audit")
print(f"64: {n} consultations without credit, {attempts} checked turns, {performed} performed")
