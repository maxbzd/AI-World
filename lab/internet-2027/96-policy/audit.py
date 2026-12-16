"""Independent offline check of the synthetic #96 trace after verify.py.

Reads only the supplied lab result and its matching generated SQLite copies;
never connects to a service. No simulated text is printed.
"""
from pathlib import Path
import copy
import json
import sys

from verify import digest, events


def audit(row, folder):
    seed = row["seed"]
    assert seed in (96001, 96041, 96073)
    here = folder / str(seed)
    clock, stock = events(here / "stock.db")
    assert clock == row["stock"]["now"] and digest(stock) == row["stock"]["journal"]
    assert {j["old"] for j in row["joint"]} == {False, True} and len(row["joint"]) == 2
    for j in row["joint"]:
        mode = "old" if j["old"] else "fresh"
        now, rows = events(here / (mode + "1.db"))
        assert events(here / (mode + "2.db")) == (now, rows)
        assert now == j["now"] and digest(rows) == j["journal"]
        if j["old"]:
            assert rows[:len(stock)] == stock
        world = f"sim96:{seed}.{mode}"
        assert j["world_id"] == world
        assert j["after"] - j["before"] == 63
        commands = {}
        requests = set()
        for seq, minute, kind, _, raw in rows[j["before"]:j["after"]+1]:
            event = json.loads(raw)
            rec = event["record"]
            req = rec["request"]
            assert event["type"] == kind and seq == rec["event_id"] == req["expected_revision"]+1
            assert minute == rec["at_minute"] == j["start"]
            assert req["world_id"] == world and req["request_id"] not in requests
            requests.add(req["request_id"])
            commands[seq] = rec

        def require(seq, action, app, person):
            v = commands[seq]
            assert v["app_id"] == app and v["principal"] == person
            assert v["request"]["kind"] == action
            return v["request"]

        a = j["publish_seq"]
        public = require(a, "publish", 1, 1)
        second = require(a+1, "publish", 2, 1)
        assert public["actor_account_id"] != second["actor_account_id"]
        assert public["payload"]["visibility"] == second["payload"]["visibility"] == "public"
        assert require(a+2, "publish", 1, 1)["payload"]["visibility"] == "followers"
        post = public["target_id"]
        assert j["target_ref"] == dict(world_id=world, kind="post", app_id=1, id=post)
        assert require(a+3, "like", 1, 4)["target_id"] == post
        assert require(a+4, "quote", 1, 2)["target_id"] == post
        assert require(j["hide_seq"], "hide", 1, 3)["target_id"] == post
        assert require(a+8, "delete", 1, 1)["target_id"] == post
        assert (j["cache_after_hide"], j["refreshed"]) == (2, 0)
        owner = require(j["edit_seq"], "edit_account", 6, 1)
        delegated = require(j["editor_seq"], "publish", 6, 2)
        revoked = require(j["revoke_seq"], "revoke_editor", 6, 1)
        assert owner["target_id"] == delegated["actor_account_id"] == revoked["actor_account_id"]
        assert revoked["target_id"] == 2

        origin = require(j["editor_seq"]-1, "publish", 6, 1)
        assert origin["payload"]["visibility"] == "followers"
        for seq, group in [(j["forward_seq"]-1, 601), (j["forward_seq"], 602)]:
            payload = require(seq, "publish_group", 6, 2)["payload"]
            assert payload["group_id"] == group and payload["text"] is None
            assert payload["origin"] == dict(world_id=world, app_id=6, post_id=origin["target_id"])
        end = j["room_revoke_seq"]
        room = require(end-2, "publish_group", 7, 1)
        like = require(end-1, "like", 7, 2)
        revoke = require(end, "revoke_room", 7, 1)
        assert room["target_id"] == like["target_id"]
        assert room["payload"]["room_id"] == revoke["payload"]["room_id"]
        assert like["actor_account_id"] == revoke["payload"]["account_id"]
        assert (j["local_room_hits"], j["global_room_hits"]) == (1, 0)
        assert require(end+1, "publish", 3, 1)["payload"]["format"] == "story"
        print(world, len(requests), "distinct commands including story;", len(rows), "rows; OK")


def negative_controls(sample, folder):
    # Change the in-memory report only. Never edit the journals.
    failures = [
        (("target_ref", "world_id"), "elsewhere"),
        (("target_ref", "id"), 0),
        (("now",), 0),
        (("editor_seq",), sample["joint"][0]["publish_seq"]),
        (("global_room_hits",), 1),
        (("refreshed",), 2),
        (("journal",), "changed"),
    ]
    for path, value in failures:
        damaged = copy.deepcopy(sample)
        obj = damaged["joint"][0]
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = value
        try:
            audit(damaged, folder)
        except AssertionError:
            continue
        raise AssertionError(("missed change", path))
    print(sample["seed"], len(failures), "altered reports rejected")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("audit.py RESULT_JSONL MEASURE_DIRECTORY")
    data = [json.loads(s) for s in Path(sys.argv[1]).read_text().splitlines()]
    assert [v["seed"] for v in data] in ([96001], [96041, 96073], [96001, 96041, 96073])
    for sample in data:
        audit(sample, Path(sys.argv[2]).resolve())
        negative_controls(sample, Path(sys.argv[2]).resolve())
