"""Read the narrow fixture schema. Never select heirs or move engine assets here."""
from collections import Counter
from hashlib import sha256
import json

YEAR = 525_960  # SimTime::years_since
DAY = 1_440


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(records, until):
    """A re-delivery keeps its seq. A conflicting payload is not a new fact."""
    seen = {}
    for row in records:
        if row["t"] > until:
            continue
        seq = row["seq"]
        require(row == seen.setdefault(seq, row), f"conflicting event #{seq}")
    require(sorted(seen) == list(range(1, len(seen) + 1)), "gap in settlement log")
    ordered = [seen[key] for key in sorted(seen)]
    require(all(a["t"] <= b["t"] for a, b in zip(ordered, ordered[1:])), "time reversal")
    return ordered


def family(records):
    """No inferred father from a mother's current partner; no text parsing."""
    people = {}

    def effects(changes):
        for subject, delta in changes:
            kind = delta["type"]
            if kind == "parent":
                key = "mother" if delta["mother"] else "father"
                require(people[subject][key] in (None, delta["parent"]),
                        "ambiguous parent replacement")
                people[subject][key] = delta["parent"]
            elif kind == "couple":
                mate = delta["with"]
                people[subject]["partner"] = mate
                people[mate]["partner"] = subject
            elif kind == "move_city":
                people[subject]["city"] = delta["city"]

    for row in records:
        event = row["payload"]
        kind = event["type"]
        if kind == "born":
            person = event["id"]
            require(person not in people, "second birth")
            people[person] = dict(born=event["born"], city=event["city"],
                                  mother=event.get("mother"), father=event.get("father"),
                                  alive=True, partner=None, traits=event["traits"])
        elif kind == "effects":
            effects(event["effects"])
        elif kind == "action_resolved":
            for action in event["actions"]:
                if action["ok"]:
                    effects(action["effects"])
        elif kind == "died":
            p = people[event["id"]]
            require(p["alive"], "second death")
            p["alive"] = False
            if p["partner"] is not None:
                people[p["partner"]]["partner"] = None
    return people


def tangible(p):
    return p["home"] + sum(v for _, v, _ in p["properties"] + p["vehicles"])


def balances(state):
    people = state["people"].values()
    return {
        **{k: sum(p[k] for p in people) for k in ("cash", "deposit", "debt", "home")},
        **{k: sum(a[1] for p in people for a in p[k]) for k in ("properties", "vehicles")},
        "company": state["company"]["cash"],
    }


def audit(world):
    """Audit actual snapshot deltas against accepted transfers, not desired rules."""
    at = world["at"]
    records = unique(world["events"], at)
    require(records[0]["payload"]["seed"] == world["seed"], "wrong world")
    graph = family(records)
    before, after = world["before"], world["after"]
    for i, p in graph.items():
        for key in ("mother", "father", "partner", "alive"):
            require(p[key] == after["people"][str(i)][key], f"lineage disagreement {i}/{key}")
    require(not graph[1]["alive"] and before["people"]["1"]["alive"], "absent boundary")
    segment = [r["payload"] for r in records if r["t"] == at]
    kinds = [x["type"] for x in segment]
    require(kinds in (["died"], ["died", "estate"], ["died", "bequest"],
                      ["died", "estate", "bequest"]), "duplicate/unexpected settlement")
    require(segment[0]["id"] == 1 and all(e["from"] == 1 for e in segment[1:]), "wrong owner")
    estate = next((e for e in segment if e["type"] == "estate"), None)
    bequest = next((e for e in segment if e["type"] == "bequest"), None)
    pre, post = balances(before), balances(after)
    firm, final = before["company"], after["company"]
    require(not final["open"] or graph.get(final["owner"], {}).get("alive"), "invalid owner")
    owner = before["people"]["1"]
    receipts = Counter()
    closing = firm["open"] and not final["open"]
    if closing:
        require(not final["employees"] and final["cash"] == 0, "closure not settled")
        # No listed shares in the fixtures. Rust rounds positive halves UP.
        shares = {int(k): v for k, v in firm["stakes"].items()}
        shares[firm["owner"]] = 1 - sum(shares.values())
        receipts.update({i: int(max(firm["cash"], 0) * s + 0.5) for i, s in shares.items()})
    else:
        require({k: v for k, v in firm.items() if k != "owner"} ==
                {k: v for k, v in final.items() if k != "owner"}, "unexpected company delta")
    rounding = sum(receipts.values()) - (pre["company"] - post["company"])
    gross = owner["cash"] + receipts[1]
    clipped = max(0, -gross) if estate else 0
    remainder = 0
    if estate:
        transfers = estate["transfers"]
        require(len(set(i for i, _ in transfers)) == len(transfers), "duplicate recipient")
        for heir, amount in transfers:
            require(graph[heir]["alive"] and amount >= 0, "invalid transfer")
            receipts[heir] += amount
        remainder = gross + clipped + owner["deposit"] - owner["debt"] - sum(v for _, v in transfers)
        require(0 <= remainder < len(transfers), "unaccounted estate cash")
    for key, p in before["people"].items():
        i, out = int(key), after["people"][key]
        clear = estate is not None and i == 1
        require(out["cash"] == (0 if clear else p["cash"] + receipts[i]), "cash mismatch")
        for kind in ("debt", "deposit"):
            require(out[kind] == (0 if clear else p[kind]), f"{kind} mismatch")
        require(out["skill"] == p["skill"], "implicit skill")
        assets = out["properties"] + out["vehicles"]
        require(len(set(a[0] for a in assets)) == len(assets), "asset collision")
        if not bequest or i not in (1, bequest["to"]):
            require(all(out[k] == p[k] for k in ("home", "properties", "vehicles", "owns")),
                    "unexpected physical transfer")

    if bequest:
        recipient = str(bequest["to"])
        old, new = before["people"][recipient], after["people"][recipient]
        require(graph[int(recipient)]["alive"] and not tangible(after["people"]["1"])
                and not after["people"]["1"]["owns"], "invalid physical transfer")
        require(bequest["home"] == owner["owns"], "home missing")
        for group in ("properties", "vehicles"):
            incoming = [v for _, v, _ in owner[group]]
            require(sorted(bequest[group]) == sorted(a[0] for a in owner[group]), "missing asset")
            if group == "properties" and bequest["home"]:
                incoming.append(owner["home"])
            additions = new[group][len(old[group]):]
            require(new[group][:len(old[group])] == old[group]
                    and sorted(v for _, v, _ in additions) == sorted(incoming)
                    and all(loan is None for _, _, loan in additions), "wrong asset or loan")

    def net(d):
        return sum(v if k != "debt" else -v for k, v in d.items())
    require(net(post) - net(pre) == rounding + clipped - remainder, "aggregate mismatch")
    return {"pre": pre, "post": post, "closing_rounding": rounding,
            "overdraft_clipped": clipped, "remainder": remainder,
            "raw_replay_extra": world["extra_on_duplicate"]}
