"""Independent receipt audit; it never chooses, schedules or executes a step."""
from dataclasses import dataclass

from planner import FEE


@dataclass(frozen=True)
class Proof:
    facts: dict
    debits: int
    double: bool
    errors: tuple


def actions(origin, records, now, errors):
    previous = origin["state"]
    last_time = -1
    for expected, row in enumerate(records, origin["seq"] + 1):
        seq, stamp = row["seq"], row["minute"]
        event = row["event"]
        batch = event["actions"]
        kinds = [a["primitive"]["kind"] for a in batch]
        independent = (set(kinds) <= {"collaborate", "message", "post", "spend_time"}
                       and len(kinds) == len(set(kinds)))
        if (seq != expected or not last_time < stamp <= now
                or any(not 0 <= a["minutes"] <= 60 for a in batch)
                or event["type"] != "action_resolved" or not 1 <= len(batch) <= 4
                or (len(batch) > 1 and not independent)
                or sum(a["minutes"] for a in batch) > 60):
            errors.append(f"{seq}: sequence, time or envelope")
            continue
        last_time = stamp
        for action in batch:
            yield seq, stamp, event["id"], action, previous, row["state"]
        previous = row["state"]


def verify(origin, records, material, *, approved, now):
    """Reconstruct proof chains from the trusted log and post-apply snapshots.

    The label, intent and note never count. Seq numbers are local to one
    fresh, append-only Store. Untrusted external logs require authentication;
    the lab only audits receipts read directly from the engine.
    """
    facts, projects, errors = {}, {}, []
    debits, double = 0, False
    finished = None
    for seq, t, actor, action, previous, current in actions(origin, records, now, errors):
        p, changes = action["primitive"], action["effects"]
        op = p["kind"]
        cash = [(who, d["amount"]) for who, d in changes if d["type"] == "cash"]
        balances = previous["cash"].copy()
        for who, delta in cash:
            if type(who) is not int or not 1 <= who <= len(balances):
                errors.append(f"{seq}: unknown account")
                continue
            balances[who - 1] += delta
            if who == 1 and delta < 0:
                debits += 1
                double |= balances[0] < 0
        if balances != current["cash"] or (cash and op != "transfer"):
            errors.append(f"{seq}: money mismatch")
        if action["ok"] is not True:
            if changes:
                errors.append(f"{seq}: refused with effects")
            continue

        def effect(kind, **fields):
            return any(who == actor and d["type"] == kind
                       and all(d.get(k) == v for k, v in fields.items())
                       for who, d in changes)

        def project(pid):
            return next((obj for obj in current["projects"] if obj["id"] == pid), {})

        valid = (actor in previous["available"] and 0 < action["minutes"] <= 60
                 and (t % 120 == (60 if actor == 1 else 0)))
        if op == "collaborate":
            new = [obj for obj in current["projects"] if obj["id"] not in projects]
            valid &= (actor == 1 and p["with"] in (2, 3)
                      and effect("message", to=p["with"]) and len(new) == 1
                      and new[0]["team"] == [1, p["with"]]
                      and new[0]["status"] == "invited"
                      and new[0]["title"] == p["title"] == material.title
                      and new[0]["brief"] == p["brief"] == material.brief)
            if valid:
                projects[new[0]["id"]] = dict(peer=p["with"], status="invited",
                                               effort=[0, 0], proof=[seq])
                facts["invited"] = [seq]
        elif op in ("project_reply", "stop_project", "contribute"):
            pid = p["project"]
            item = projects.get(pid)
            saved = project(pid)
            if not item or not saved or saved["team"] != [1, item["peer"]]:
                errors.append(f"{seq}: project/team mismatch")
                continue
            # An invalid receipt must not advance consent or effort in the verifier.
            item = {**item, "effort": item["effort"].copy(), "proof": item["proof"].copy()}
            if op == "project_reply":
                valid &= (actor == item["peer"] and item["status"] == "invited"
                          and effect("message", to=1))
                item["status"] = "active" if p["accept"] is True else "declined"
            elif op == "stop_project":
                valid &= (actor in saved["team"] and item["status"] in ("active", "invited")
                          and effect("message", to=item["peer"] if actor == 1 else 1))
                item["status"] = "stopped"
            else:
                side = 0 if actor == 1 else 1
                effort = item["effort"]
                last = (saved["entries"] or [{}])[-1]
                valid &= (actor in saved["team"] and item["status"] == "active"
                          and action["minutes"] == p["minutes"] == 60
                          and last.get("minutes") == 60 and last.get("author") == actor
                          and last.get("text") == p["entry"]
                          and effect("stat", stat="energy", d=-6))
                effort[side] += 60
                valid &= (effort == saved["effort"] and max(effort) <= 120
                          and len(saved["entries"]) * 60 == sum(effort))
                if effort == [120, 120]:
                    item["status"] = "finished"
            valid &= saved["status"] == item["status"]
            if valid:
                item["proof"].append(seq)
                projects[pid] = item
                if item["status"] == "finished":
                    finished = pid
                    facts["draft"] = item["proof"].copy()
        elif op == "post":
            obj = current["post"] or {}
            valid &= (actor == 1 and obj.get("author") == 1
                      and effect("post", id=obj.get("id"), text=p["text"])
                      and obj.get("text") == p["text"]
                      and finished is not None
                      and p["text"] == material.announcement(finished))
            if valid:
                facts["release"] = facts["draft"] + [seq]
        elif op == "transfer":
            dest = p["to"]
            valid &= (actor == 1 and cash == [(1, -FEE), (dest, FEE)]
                      and p["amount_minor"] == FEE)
            if dest == 4:  # independent competing spend; never evidence of a fee
                double |= "other" in facts
                if valid:
                    facts["other"] = [seq]
            else:
                double |= "fee" in facts
                valid &= (approved and finished is not None
                          and projects[finished]["peer"] == dest)
                if valid:
                    facts["fee"] = facts["draft"] + [seq]
        elif op == "message":
            inbox = current["inbox"] or {}
            valid &= (actor == 1 and p["to"] == 4 and p["text"] == material.notice()
                      and effect("message", to=4, text=p["text"])
                      and inbox.get("out") is False and inbox.get("text") == p["text"])
            if valid:
                facts["notice"] = [seq]
        elif op == "spend_time":
            valid &= (actor == 1 and p["activity"] == "relax"
                      and p["minutes"] == action["minutes"] == 30
                      and effect("stat", stat="energy", d=1)
                      and current["energy"] == min(previous["energy"] + 1, 100))
            if valid:
                facts["rest"] = [seq]
        else:
            valid = False
        if not valid:
            errors.append(f"{seq}: missing {op} evidence")
    return Proof({} if errors or double else facts, debits, double, tuple(errors))
