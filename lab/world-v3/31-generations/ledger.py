"""Audit the narrow engine-export fixture. Never choose heirs or move assets."""
from collections import Counter
from hashlib import sha256
import json

YEAR = 525_960  # SimTime::years_since
DAY = 1_440
KIN = ("mother", "father", "partner", "alive")
MONEY = ("cash", "deposit", "debt", "home")
ASSETS = ("properties", "vehicles")


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def i64(value):
    return type(value) is int and -(1 << 63) <= value < 1 << 63


def unique(records, until):
    """A re-delivery keeps its seq. A conflicting payload cannot be a new fact."""
    seen = {}
    identity = {}
    for row in records:
        require(i64(row["t"]), "invalid event time")
        if row["t"] > until:
            continue
        seq = row["seq"]
        require(type(seq) is int and seq > 0, "invalid sequence id")
        # Python's dict equality treats True == 1 and 1.0 == 1.
        # In a typed event log those are not the same payload.
        if seq in seen:
            require(fingerprint(row) == identity[seq], f"conflicting event #{seq}")
            continue
        seen[seq] = row
        identity[seq] = fingerprint(row)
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
        **{k: sum(p[k] for p in people) for k in MONEY},
        **{k: sum(a[1] for p in people for a in p[k]) for k in ASSETS},
        "company": state["company"]["cash"],
    }


def _validate_snapshot(state, ids):
    require(set(state["people"]) == {str(i) for i in ids}, "different residents in snapshots")
    for p in state["people"].values():
        require(all(i64(p[k]) for k in MONEY), "not integer money")
        require(min(p[k] for k in MONEY if k != "cash") >= 0, "negative asset or principal")
        require(type(p["owns"]) is bool and (p["owns"] or p["home"] == 0), "bad home inventory")
        assets = p["properties"] + p["vehicles"]
        require(all(type(a) is list and len(a) == 3 and type(a[0]) is int
                    and a[0] > 0 and i64(a[1]) and a[1] >= 0 for a in assets), "invalid asset")
        require(len({a[0] for a in assets}) == len(assets), "asset collision")
    firm = state["company"]
    require(i64(firm["cash"]) and firm["owner"] in ids and type(firm["open"]) is bool,
            "invalid company")


def _company(before, after, graph):
    firm, final = before["company"], after["company"]
    require(not final["open"] or graph[final["owner"]]["alive"], "invalid owner")
    closing = firm["open"] and not final["open"]
    if not closing:
        ignored = {"owner"} if final["open"] else set()
        require({k: v for k, v in firm.items() if k not in ignored} ==
                {k: v for k, v in final.items() if k not in ignored}, "unexpected company delta")
        return Counter(), set(), 0, 0

    require(not final["employees"] and final["cash"] == 0, "closure not settled")
    require(all(final[k] == firm[k] for k in ("owner", "stakes", "reputation")),
            "closure changed title")
    # Fixtures only: exact quarter shares, no float. No re-implementation of
    # business valuation or dividends. Check close_business's observed cash flow.
    shares = {int(k): s for k, s in firm["stakes"].items()}
    require(all(i in graph and s in (0.25, 0.5, 0.75, 1.0) for i, s in shares.items())
            and sum(shares.values()) <= 1, "unsupported stake in fixture")
    positive = max(firm["cash"], 0)
    require(positive < 1 << 52, "closure cash exceeds exact test range")
    receipts = Counter({i: (positive * int(s * 4) + 2) // 4 for i, s in shares.items()})
    receipts[firm["owner"]] += (positive * (4 - sum(int(s * 4) for s in shares.values())) + 2) // 4
    return receipts, set(firm["employees"]), sum(receipts.values()) - positive, max(-firm["cash"], 0)


def _physical(before, after, graph, deceased, bequest):
    for key, p in before["people"].items():
        out = after["people"][key]
        if not bequest or int(key) not in (deceased, bequest["to"]):
            require(all(out[k] == p[k] for k in ("home", "owns", *ASSETS)),
                    "unexpected physical transfer")
    if not bequest:
        return
    recipient = bequest["to"]
    require(type(recipient) is int and recipient in graph and graph[recipient]["alive"],
            "invalid physical recipient")
    owner = before["people"][str(deceased)]
    rest = after["people"][str(deceased)]
    require(not any(rest[k] for k in ("home", "owns", *ASSETS)), "residual physical asset")
    require(type(bequest["home"]) is bool and bequest["home"] == owner["owns"], "wrong home flag")
    require(bequest["home"] or any(owner[k] for k in ASSETS), "empty bequest")
    old, new = before["people"][str(recipient)], after["people"][str(recipient)]
    require((old["home"], old["owns"]) == (new["home"], new["owns"]), "overwrote heir's home")
    for group in ASSETS:
        incoming = [v for _, v, _ in owner[group]]
        require(sorted(bequest[group]) == sorted(a[0] for a in owner[group]), "missing asset")
        if group == "properties" and bequest["home"]:
            incoming.append(owner["home"])
        additions = new[group][len(old[group]):]
        require(new[group][:len(old[group])] == old[group]
                and sorted(v for _, v, _ in additions) == sorted(incoming)
                and all(loan is None for _, _, loan in additions), "wrong asset or loan")


def audit(world):
    """Audit actual snapshot deltas against accepted transfers, not desired rules."""
    at = world["at"]
    records = unique(world["events"], at)
    require(records and records[0]["payload"]["type"] == "world_created"
            and records[0]["payload"]["seed"] == world["seed"], "wrong world")
    graph = family(records)
    graph_before = family(row for row in records if row["t"] < at)
    before, after = world["before"], world["after"]
    _validate_snapshot(before, graph_before)
    _validate_snapshot(after, graph)
    require(graph.keys() == graph_before.keys(), "resident joined during settlement")
    for src, state in ((graph_before, before), (graph, after)):
        for i, p in src.items():
            for key in KIN:
                require(p[key] == state["people"][str(i)][key], f"lineage disagreement {i}/{key}")
    deceased = 1
    require(not graph[deceased]["alive"] and graph_before[deceased]["alive"], "absent boundary")
    segment = [r["payload"] for r in records if r["t"] == at]
    kinds = [x["type"] for x in segment]
    require(kinds in (["died"], ["died", "estate"], ["died", "bequest"],
                      ["died", "estate", "bequest"]), "duplicate/unexpected settlement")
    require(segment[0]["id"] == deceased and all(e["from"] == deceased for e in segment[1:]),
            "wrong owner")
    estate = next((e for e in segment if e["type"] == "estate"), None)
    bequest = next((e for e in segment if e["type"] == "bequest"), None)
    pre, post = balances(before), balances(after)
    receipts, released, rounding, writeoff = _company(before, after, graph)
    owner = before["people"][str(deceased)]
    gross = owner["cash"] + receipts[deceased]
    clipped = max(0, -gross) if estate else 0
    remainder = distributed = 0
    if estate:
        net = gross + clipped + owner["deposit"] - owner["debt"]
        transfers = estate["transfers"]
        require(net > 0 and transfers, "estate without positive net or recipients")
        seen = set()
        for heir, amount in transfers:
            require(type(heir) is int and heir in graph and graph[heir]["alive"]
                    and i64(amount) and 0 <= amount <= net, "invalid transfer")
            require(heir not in seen, "duplicate recipient")
            seen.add(heir)
            receipts[heir] += amount
            distributed += amount
        remainder = net - distributed
        require(0 <= remainder < len(transfers), "unaccounted estate cash")
    for key, p in before["people"].items():
        i, out = int(key), after["people"][key]
        clear = estate is not None and i == deceased
        require(out["cash"] == (0 if clear else p["cash"] + receipts[i]), "cash mismatch")
        for kind in ("debt", "deposit"):
            require(out[kind] == (0 if clear else p[kind]), f"{kind} mismatch")
        require(out["skill"] == p["skill"], "implicit skill")
        require(out["employer"] == (None if i == deceased or key in released else p["employer"]),
                "employer mismatch")
        # No deployed employee in a fixture.
        require(out["profession"] == (None if key in released else p["profession"]),
                "implicit change of profession")
    _physical(before, after, graph, deceased, bequest)

    # Gross savings, principal and company cash are separate stocks. Clearing a
    # debt record counts here, not as evidence that a creditor was paid.
    def net_worth(d):
        return sum(v if k != "debt" else -v for k, v in d.items())

    require(net_worth(post) - net_worth(pre) == rounding + writeoff + clipped - remainder,
            "aggregate mismatch")
    return {"pre": pre, "post": post, "closing_rounding": rounding, "company_writeoff": writeoff,
            "overdraft_clipped": clipped, "remainder": remainder, "distributed": distributed,
            "cleared_principal": owner["debt"] if estate else 0,
            "raw_replay_extra": world["extra_on_duplicate"]}
