"""Synthetic schedule and voluntary peer policy, separate from the planner."""
from dataclasses import asdict, dataclass
from itertools import chain

from audit import verify
from engine import Journal
from planner import FEE, GAPS, REPLY_WINDOWS, Goal, Material, View, choose, compile_graph


@dataclass(frozen=True)
class World:
    seed: int
    cash: int = FEE
    replies: tuple = ("yes", "yes")
    approved: bool = True
    cancel_at: int | None = None
    competing_at: int | None = None

    def __post_init__(self):
        if (type(self.cash) is not int or not 0 <= self.cash <= 10 * FEE
                or len(self.replies) != 2
                or set(self.replies) - {"yes", "no", "late", "leave", "silent"}
                or type(self.approved) is not bool):
            raise ValueError("invalid fixture")


def observe(journal, approved):
    """Read current project state and owner's previous acts, not future choices."""
    state = journal.last["state"]
    done = set()
    invitations = {}
    for row in journal.records:
        if row["event"]["id"] != 1:
            continue
        for action in row["event"]["actions"]:
            if not action["ok"]:
                continue
            p = action["primitive"]
            if p["kind"] == "collaborate":
                invitations[p["with"]] = row["minute"] // 120
            elif p["kind"] == "transfer" and p["to"] in (2, 3):
                done.add("fee")
            elif p["kind"] == "message" and p["to"] == 4:
                done.add("notice")
            elif p["kind"] == "post":
                done.add("release")
            elif p["kind"] == "spend_time":
                done.add("rest")

    obj = max(state["projects"], key=lambda p: p["id"], default=None)
    project = peer = invited_at = None
    failure = ""
    if obj:
        peer = obj["team"][1]
        if obj["status"] == "declined":
            failure = "declined"
        elif obj["status"] == "stopped":
            closer = next(row["event"]["id"] for row in reversed(journal.records)
                          if any(a["ok"] and a["primitive"]["kind"] == "stop_project"
                                 and a["primitive"]["project"] == obj["id"]
                                 for a in row["event"]["actions"]))
            failure = "timeout" if closer == 1 else "left"
        else:
            done.add("invite")
            project = obj["id"]
            invited_at = invitations[peer]
            if obj["status"] in ("active", "finished"):
                done.add("consent")
            if obj["effort"][0] >= 60:
                done.add("part1")
            if obj["effort"][0] == 120:
                done.add("part2")
            if obj["status"] == "finished":
                done.add("draft")
    return View(state["cash"][0], state["energy"], tuple(state["known"]),
                tuple(state["available"]), approved, project, peer, invited_at,
                frozenset(done), tuple(invitations), failure)


def react(journal, world, material, window):
    """Only the other participant decides to reply/work/leave, via real Judge."""
    v = observe(journal, world.approved)
    if not v.project or "draft" in v.done or v.peer not in v.active:
        return
    mode = world.replies[v.peer - 2]
    if "consent" not in v.done:
        if mode == "silent" or window - v.invited_at < (2 if mode == "late" else 1):
            return
        primitive = dict(kind="project_reply", project=v.project, accept=mode != "no")
    elif mode == "leave":
        primitive = dict(kind="stop_project", project=v.project)
    else:
        item = next(x for x in journal.last["state"]["projects"] if x["id"] == v.project)
        index = item["effort"][1] // 60
        if index >= 2:
            return
        primitive = dict(kind="contribute", project=v.project,
                         entry=material.partner[index], minutes=60)
    row = journal.act(f"peer:{window}", window * 120, v.peer,
                      "Решение приглашённого", [primitive])
    return row["event"]["actions"][0]["ok"]


def run(bridge, request, world, mode="graph", material=Material(), restart_at=None,
        include_log=False, preferred=2):
    if preferred not in (2, 3):
        raise ValueError("unknown first contact")
    goal = Goal.read(request)
    missing_rule = next((name for name in goal.needs if name in GAPS), "")
    order = [] if missing_rule else compile_graph(goal.needs)
    journal = Journal(bridge, world.seed, world.cash)
    def intact(minute):
        proof = verify(journal.origin, journal.records, material,
                       approved=world.approved, now=minute)
        return not proof.errors and not proof.double

    trace = []
    code, missing = "gap", missing_rule
    windows = 0
    if not missing_rule:
        for window in range(goal.windows):
            if window == restart_at:
                journal = Journal.resume(bridge, journal.checkpoint())
            if window == world.cancel_at:
                view = observe(journal, world.approved)
                code, missing = "cancelled", next(n for n in order if n not in view.done)
                if view.project and "draft" not in view.done:
                    windows = window + 1
                    stop = dict(kind="stop_project", project=view.project)
                    row = journal.act("cancel", window * 120 + 60, 1, "Отмена", [stop])
                    if not row["event"]["actions"][0]["ok"]:
                        code, missing = "judge_owner", "close"
                break
            windows = window + 1
            if react(journal, world, material, window) is False:
                code, missing = "judge_peer", "participant"
                break
            if not intact(window * 120):
                code, missing = "unverified", "peer_evidence"
                break
            view = observe(journal, world.approved)
            if set(goal.needs) <= view.done:
                code, missing = "complete", ""
                break
            minute = window * 120 + 60
            if world.competing_at == window:
                # The other goal owns this one slot. It cannot confer a fee.
                journal.act("other", minute, 1, "Независимый перевод редактору",
                            [dict(kind="transfer", to=4, amount_minor=FEE)])
                view = observe(journal, world.approved)
                if "fee" in goal.needs and "fee" not in view.done and view.cash < FEE:
                    code, missing = "funds", "fee"
                    break
                continue
            if mode == "single" and trace:
                # The native single-decision control may receive a peer answer
                # but never gets another owner decision.
                if "invite" in view.done and "consent" not in view.done:
                    if window - view.invited_at < REPLY_WINDOWS:
                        continue
                    code, missing = "timeout", "consent"
                    break
                code, missing = "one_decision", next(n for n in order if n not in view.done)
                break

            choice = choose(mode, goal, order, view, window, material, preferred)
            trace.append(dict(window=window, **asdict(choice)))
            if choice.code == "wait":
                continue
            if not choice.step:
                code, missing = choice.code, choice.missing
                break
            step = choice.step
            if (step.subject != 1 or step.max_minutes > 60 or step.reserve_minor > view.cash
                    or (step.reserve_minor and not view.approved)):
                raise ValueError("invalid proposal")
            identity = (step.primitive.get("with") if step.operation == "invite"
                        else view.project)
            key = f"owner:{identity}:{step.operation}"
            batch = [step]
            if mode == "single":
                # Give the control every immediately feasible independent action
                # in one native decision, including a joint Message + Relax.
                for node in ("notice", "rest"):
                    if node in order and node != step.operation:
                        extra = choose(mode, goal, [node], view, window, material, preferred)
                        trace[-1]["visited"] += extra.visited
                        limit = sum(s.max_minutes for s in batch)
                        if extra.step and limit + extra.step.max_minutes <= 60:
                            batch.append(extra.step)
                trace[-1]["batch"] = [asdict(x) for x in batch]
            row = journal.act(key, minute, 1, "Свободное окно", [x.primitive for x in batch])
            resolved = row["event"]["actions"]
            if any(not item["ok"] for item in resolved):
                code, missing = "judge_owner", next(
                    s.operation for s, a in zip(batch, resolved, strict=True) if not a["ok"])
                break
            if any(a["minutes"] > s.max_minutes for a, s in zip(resolved, batch, strict=True)):
                raise ValueError("turn exceeded reserved duration")
            if not intact(minute):
                code, missing = "unverified", step.operation
                break
            if set(goal.needs) <= observe(journal, world.approved).done:
                code, missing = "complete", ""
                break
        else:
            view = observe(journal, world.approved)
            code, missing = "deadline", next(n for n in order if n not in view.done)

    check = verify(journal.origin, journal.records, material,
                   approved=world.approved, now=120 * windows - 1)
    confirmed = set(goal.needs) <= check.facts.keys() and not check.errors and not check.double
    false_success = code == "complete" and not confirmed
    if false_success:
        code, missing = "unverified", "proof"
    partial = code != "complete" and bool(check.facts.keys() - {"other"})
    actions = list(chain.from_iterable(row["event"]["actions"] for row in journal.records))
    result = {
        "outcome": "complete" if code == "complete" else "partial" if partial else "stopped",
        "reason": code, "missing": missing, "extension": GAPS.get(missing_rule),
        "proof": check.facts, "false_success": false_success, "double": check.double,
        "errors": list(check.errors), "steps": len(actions), "windows": windows,
        "minutes": sum(a["minutes"] for a in actions), "calls": journal.last["calls"],
        "spent_minor": world.cash - journal.last["state"]["cash"][0],
        "visited": sum(len(c["visited"]) for c in trace),
        "origin": journal.origin["digest"],
    }
    if include_log:
        result.update(trace=trace, records=journal.records, start=journal.origin)
    return result
