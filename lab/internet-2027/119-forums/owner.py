#!/usr/bin/env python3
"""Opt-in owner intervention. Takes only a fresh fictional 11901 test save."""
import json
import os
import sys
from pathlib import Path

from verify import rows, run


def main():
    if os.environ.get("AIWORLD_FORUMS") != "1":
        raise SystemExit("Сначала явно включите AIWORLD_FORUMS=1")
    bin_dir, db = (Path(p).resolve() for p in sys.argv[1:])
    clock, events = rows(db)
    if (len(events) != 33 or events[0][2] != "world_created"
            or json.loads(events[0][-1])["seed"] != 11901
            or any(k != "born" for _, _, k, _, _ in events[1:])):
        raise SystemExit("Нужна новая тестовая копия с seed 11901 и 32 жителями.")
    adults = [r["id"] for *_, raw in events[1:]
              if not (r := json.loads(raw))["real"] and r["born"] < int(clock) - 19 * 365 * 1440]
    cmd = bin_dir / "aiworld-forums"
    game = bin_dir / "aiworld"
    first = json.loads(run(cmd, db))
    print("AI World · Режим Бога. Назначенные действия в копии симуляции", first)

    def write(i, **payload):
        actor = adults[i]
        status = json.loads(run(cmd, db))
        if status["world_id"] != first["world_id"]:
            raise RuntimeError("Смена мира")
        data = dict(world_id=first["world_id"], request_id=f"owner-{status['revision']}",
                    actor=actor, expected_revision=status["revision"],
                    expected_minute=status["at_minute"], payload=payload)
        answer = json.loads(run(cmd, db, "--stdin", "--intervene", "--resident", str(actor), payload=data))
        if not answer["accepted"]:
            raise RuntimeError(answer)
        print(f"№{actor}: {payload['kind']} → событие {answer['event_ids'][0]}, {answer['cost_minutes']} мин")
        return answer["event_ids"][0]

    def read(who=None, **query):
        args = [] if who is None else ["--resident", str(adults[who])]
        snapshot = run(cmd, db, "--stdin", *args, payload=dict(world_id=first["world_id"], query=query))
        print(json.dumps(json.loads(snapshot)["data"], ensure_ascii=False, indent=2))

    section = write(0, kind="create", service="reddit", title="Театральная мастерская",
                    rules=dict(text="Проверяем смету до закупки", voting=True, members_only=False))
    question = write(1, kind="ask", section=section, text="Сколько стоят три отреза ткани с доставкой?",
                     batch=dict(units=3, unit_minor=4000, delivery_minor=345))
    popular = write(2, kind="reply", parent=question, text="Три раза по 40", total_minor=12000)
    quiet = write(3, kind="reply", parent=popular, text="Нужно добавить доставку один раз.", total_minor=12345)
    for i in (4, 5, 6):
        write(i, kind="vote", target=popular, value=1)
    run(game, db, "run", "--minutes", "15", "--parallel", "0")
    write(1, kind="accept", thread=question, reply=popular)
    read(kind="open", thread=question, archive=False, order="top")
    for i, reply, method in [(7, quiet, "line"), (8, quiet, "sum"), (9, popular, "line")]:
        write(i, kind="verify", reply=reply, method=method)
        read(i, kind="mine", reply=reply)
    write(0, kind="moderate", thread=question, status="closed")
    read(kind="search", service="reddit", order="new", text="ткани")


if __name__ == "__main__":
    main()
