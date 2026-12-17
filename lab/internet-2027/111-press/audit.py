"""Independent check on exported, synthetic scenario samples; no engine imports."""
import collections
import copy
import json
import sys
from pathlib import Path


def facts(rows):
    out = {}
    for seq, at, kind, subject, payload in rows:
        if kind != "action_resolved":
            continue
        for a in payload["actions"]:
            if a["primitive"]["kind"] != "start_business" or not a["ok"]:
                continue
            for who, d in a["effects"]:
                if d["type"] == "found_business":
                    assert who == subject == payload["id"] and d["capital_minor"] > 0
                    assert [who, dict(type="cash", amount=-d["capital_minor"])] in a["effects"]
                    out[seq, d["id"]] = dict(at=at, hero=who)
    return out


def compare(s):
    def count(label):
        by_card = collections.defaultdict(set)
        by_fact = collections.defaultdict(set)
        for g in s["groups"]:
            for a in g["articles"]:
                fact = (s["world_id"], g["source"]["seq"], g["fact"], g["source"]["firm"])
                key = label(a, fact)
                by_card[key].add(fact)
                by_fact[fact].add(key)
        return dict(cards=len(by_card), split=sum(len(v) > 1 for v in by_fact.values()),
                    merged=sum(len(v) > 1 for v in by_card.values()))
    return dict(A=count(lambda a, f: a["article"]), B=count(lambda a, f: a["current"]["title"]),
                C=count(lambda a, f: f))


def audit(trace):
    assert __debug__, "Run without -O"
    rows = trace["records"]
    origins = facts(rows)
    first = trace["front"]
    assert [len(g["articles"]) for g in first["groups"]] == [3, 1]
    assert len(origins) == 2
    assert compare(first) == {
        "A": dict(cards=4, split=1, merged=0), "B": dict(cards=3, split=1, merged=1),
        "C": dict(cards=2, split=0, merged=0)}
    requests = {}
    by_id = {}
    for seq, at, kind, subject, payload in rows:
        if kind != "press_v1":
            continue
        assert subject is None and payload["type"] == kind and payload["record"]["payload_version"] == 1
        r = payload["record"]["request"]
        assert r["world_id"] == first["world_id"]
        assert seq == r["expected_revision"] + 1 and at == r["expected_minute"]
        assert seq not in requests and r["request_id"] not in by_id
        by_id[r["request_id"]] = seq
        requests[seq] = r
    assert len(requests) == 33 and list(requests) == sorted(requests)
    assert len(trace["story"]) == len(set(x[0] for x in trace["story"])) == 4
    publications = [r for r in requests.values() if r["action"]["kind"] == "publish"]
    assert len(publications) == 5
    assert sorted(trace["work"]) == sorted([r["actor"], r["expected_minute"], 25] for r in publications)
    for stage, expected in [("front", [3, 1]), ("corrected", [3, 1]), ("removed", [1, 1]), ("quiet", [])]:
        snap = trace[stage]
        assert snap["world_id"] == first["world_id"] and snap["seed"] == str(trace["seed"])
        assert "desk" not in snap and "private_" not in json.dumps(snap)
        if stage == "quiet":
            assert all(not g["articles"] and g["source"]["seq"] > 19 for g in snap["groups"])
            continue
        assert [len(g["articles"]) for g in snap["groups"][:2]] == expected
        assert all(not g["articles"] for g in snap["groups"][2:])
        assert len({g["source"]["seq"] for g in snap["groups"][:2]}) == 2
        visible = set()
        for group in snap["groups"][:2]:
            source = group["source"]
            origin = origins[source["seq"], source["firm"]]
            assert group["fact"] == "opened" and group["at_minute"] == origin["at"]
            for a in group["articles"]:
                oid, aid, edition = a["outlet"], a["article"], a["current"]
                assert aid not in visible
                visible.add(aid)
                outlet, article = requests[oid], requests[aid]
                author = outlet["actor"]
                reviewer = outlet["action"]["reviewer"]
                assert len({author, reviewer, origin["hero"]}) == 3
                assert outlet["action"]["kind"] == "open" and a["name"] == outlet["action"]["name"]
                assert article["actor"] == author and article["action"]["source"] == source
                assert article["action"]["kind"] == "gather" and article["action"]["outlet"] == oid
                ops = [(seq, req) for seq, req in requests.items() if seq <= snap["revision"]
                       and req["action"].get("article") == aid]
                assert not any(r["action"]["kind"] == "withdraw" for _, r in ops)
                assert not any(r["action"] == {"kind":"close","outlet":oid}
                               for seq, r in requests.items() if seq <= snap["revision"])
                (asked, ask), (answered, answer) = ops[:2]
                assert oid < aid < asked < answered
                assert ask["actor"] == author and ask["action"]["kind"] == "ask"
                assert answer["actor"] == origin["hero"] and answer["action"]["kind"] == "respond"
                quote = answer["action"]["public_quote"]
                if quote is None:
                    assert edition["comment_status"] == "declined" and "public_quote" not in edition
                else:
                    assert edition["comment_status"] == "on_record" and edition["public_quote"] == quote
                printed = [(seq, req) for seq, req in ops if req["action"]["kind"] == "publish"]
                assert edition["version"] == len(printed)
                pub, p = printed[-1]
                assert p["actor"] == author and edition["published_seq"] == pub
                assert edition["at_minute"] == p["expected_minute"] <= snap["now_minutes"]
                draft = p["action"]["draft_seq"]
                reviews = [(seq, r) for seq, r in ops if r["action"]["kind"] == "review"
                           and r["action"]["draft_seq"] == draft]
                assert len(reviews) == 1
                rev, review = reviews[0]
                assert answered < draft < rev < pub
                assert review["actor"] == reviewer and review["action"]["approve"] is True
                d = requests[draft]
                assert d["actor"] == author and d["action"]["article"] == aid
                assert d["action"]["kind"] == "edit"
                assert edition["title"] == d["action"]["title"]
                assert edition["editorial_copy"] == d["action"]["copy"]
                if len(printed) > 1:
                    assert edition["correction"] == d["action"]["correction"]
                    assert edition["previous_seq"] == printed[-2][0]
                    assert pub == trace["correction"] and p["expected_minute"]-printed[-2][1]["expected_minute"] >= 1440
        assert trace["story"][0][1] in visible
    assert "к среде" not in json.dumps(trace["corrected"], ensure_ascii=False)
    assert trace["corrected"]["groups"][0]["articles"][0]["current"]["version"] == 2
    assert trace["quiet"]["now_minutes"] - trace["corrected"]["now_minutes"] == 7*1440


def controls(trace):
    count = 0
    for i in range(10):
        t = copy.deepcopy(trace)
        article = t["front"]["groups"][0]["articles"][0]
        if i == 0:
            article["current"]["public_quote"] = "invented"
        if i == 1:
            t["front"]["groups"][0]["source"]["firm"] += 1
        if i == 2:
            t["records"][0][4]["actions"][0]["ok"] = False
        if i == 3:
            t["work"].append(t["work"][0])
        if i == 4:
            article["current"]["version"] = 3
        if i == 5:
            t["corrected"]["groups"][0]["articles"][0] = article
        if i == 6:
            t["removed"]["groups"][0]["articles"].append(t["front"]["groups"][0]["articles"][2])
        if i == 7:
            t["quiet"]["groups"].append(t["front"]["groups"][0])
        if i == 8:
            t["front"]["desk"] = []
        if i == 9:
            review = next(r for r in t["records"] if r[2] == "press_v1" and
                          r[4]["record"]["request"]["action"]["kind"] == "review")
            review[4]["record"]["request"]["action"]["approve"] = False
        try:
            audit(t)
        except (AssertionError, KeyError, ValueError):
            count += 1
        else:
            raise AssertionError(f"accepted mutation {i}")
    return count


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) < 2:
        raise SystemExit("provide trace JSON files; do not use -O")
    for file in sys.argv[1:]:
        trace = json.loads(Path(file).read_text())
        audit(trace)
        print(file, "ok", controls(trace), "mutations rejected")
