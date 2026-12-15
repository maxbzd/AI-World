"""Synthetic schedule and voluntary peer policy, separate from the planner."""
from dataclasses import asdict, dataclass
from itertools import chain

from audit import verify
from engine import Journal
from planner import FEE, GAPS, REPLY_WINDOWS, Goal, Material, View, choose, compile_graph
from scheduling import Conditions, TURN, announce, choose_contact, collect, delivered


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


def react(journal, world, material, window, opens_at=(0, 0)):
    """Only the other participant decides to reply/work/leave, via real Judge."""
    v = observe(journal, world.approved)
    if (not v.project or "draft" in v.done or v.peer not in v.active
            or window < opens_at[v.peer - 2]):
        return
    mode = world.replies[v.peer - 2]
    if "consent" not in v.done:
        waited = window - v.invited_at
        if mode == "silent" or not (2 if mode == "late" else 1) <= waited <= REPLY_WINDOWS:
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
        include_log=False, preferred=2, policy=None, conditions=None):
    if (policy is None) != (conditions is None) or policy is not None and mode != "graph":
        raise ValueError("scheduler needs a separate trusted fixture")
    if preferred not in (2, 3):
        raise ValueError("unknown first contact")
    goal = Goal.read(request)
    missing_rule = next((name for name in goal.needs if name in GAPS), "")
    order = [] if missing_rule else compile_graph(goal.needs)
    journal = Journal(bridge, world.seed, world.cash)
    context = conditions or Conditions()
    announce(journal, context.announcements)
    prelude = len(journal.records)
    observations = delivered(journal.origin, journal.records[:prelude], TURN)

    def proof_origin():
        return journal.records[prelude - 1] if prelude else journal.origin

    def intact(minute):
        proof = verify(proof_origin(), journal.records[prelude:], material,
                       approved=world.approved, now=minute)
        return not proof.errors and not proof.double

    trace = []
    code, missing = "gap", missing_rule
    windows = 0
    if not missing_rule:
        for window in range(goal.windows):
            budget = context.owner_minutes[window]
            if window == restart_at:
                journal = Journal.resume(bridge, journal.checkpoint())
                observations = delivered(journal.origin, journal.records[:prelude], window * 120 + TURN)
            if window == world.cancel_at:
                view = observe(journal, world.approved)
                code, missing = "cancelled", next(n for n in order if n not in view.done)
                if view.project and "draft" not in view.done:
                    if budget < 25:
                        if policy is not None:
                            trace.append(dict(window=window, code="close_pending", visited=()))
                        break
                    windows = window + 1
                    stop = dict(kind="stop_project", project=view.project)
                    row = journal.act("cancel", window * 120 + TURN, 1, "Отмена", [stop])
                    action = row["event"]["actions"][0]
                    if action["minutes"] > budget:
                        raise ValueError("cancellation exceeded time budget")
                    if not action["ok"]:
                        code, missing = "judge_owner", "close"
                break
            windows = window + 1
            if react(journal, world, material, window, context.opens_at) is False:
                code, missing = "judge_peer", "participant"
                break
            if not intact(window * 120):
                code, missing = "unverified", "peer_evidence"
                break
            view = observe(journal, world.approved)
            if set(goal.needs) <= view.done:
                code, missing = "complete", ""
                break
            minute = window * 120 + TURN
            if world.competing_at == window and budget >= 10:
                # The other goal owns this one slot. It cannot confer a fee.
                row = journal.act("other", minute, 1, "Независимый перевод редактору",
                                  [dict(kind="transfer", to=4, amount_minor=FEE)])
                if (row["event"]["actions"][0]["minutes"] > budget or not intact(minute)):
                    raise ValueError("invalid competing expense")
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

            pick, used_announcements = (choose_contact(policy, view, observations, window)
                                         if policy else (preferred, ()))
            choice = choose(mode, goal, order, view, window, material, pick)
            trace.append(dict(window=window, **asdict(choice)))
            if policy:
                trace[-1].update(preferred=pick, availability_seq=used_announcements,
                                 owner_budget=budget)
            if choice.code == "wait":
                continue
            if not choice.step:
                code, missing = choice.code, choice.missing
                break
            step = choice.step
            batch = [step]
            if policy:
                batch, scans = collect(policy, choice, goal, order, view, window,
                                       material, pick, budget)
                trace[-1]["visited"] += scans
                trace[-1]["batch"] = [asdict(x) for x in batch]
                if not batch:
                    trace[-1]["code"] = "wait_time_budget"
                    continue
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
            if (any(s.subject != 1 or s.max_minutes < 0 for s in batch)
                    or sum(s.max_minutes for s in batch) > budget
                    or sum(s.reserve_minor for s in batch) > view.cash
                    or (any(s.reserve_minor for s in batch) and not view.approved)):
                raise ValueError("invalid proposal")
            step = batch[0]
            identity = (step.primitive.get("with") if step.operation == "invite"
                        else view.project)
            key = f"owner:{identity}:{step.operation}"
            row = journal.act(key, minute, 1, "Свободное окно", [x.primitive for x in batch])
            resolved = row["event"]["actions"]
            checked = tuple(zip(resolved, batch, strict=True))
            if any(a["primitive"] != s.primitive or not 0 <= a["minutes"] <= s.max_minutes
                   for a, s in checked):
                raise ValueError("turn differs from signed budget or requested primitive")
            if not intact(minute):
                code, missing = "unverified", step.operation
                break
            if any(not a["ok"] for a in resolved):
                code, missing = "judge_owner", next(s.operation for a, s in checked if not a["ok"])
                break
            if set(goal.needs) <= observe(journal, world.approved).done:
                code, missing = "complete", ""
                break
        else:
            view = observe(journal, world.approved)
            code, missing = "deadline", next(n for n in order if n not in view.done)

    check = verify(proof_origin(), journal.records[prelude:], material,
                   approved=world.approved, now=120 * windows - 1)
    confirmed = set(goal.needs) <= check.facts.keys() and not check.errors and not check.double
    false_success = code == "complete" and not confirmed
    if false_success:
        code, missing = "unverified", "proof"
    partial = code != "complete" and bool(check.facts.keys() - {"other"})
    goal_records = journal.records[prelude:]
    actions = list(chain.from_iterable(row["event"]["actions"] for row in goal_records))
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
    if policy:
        close_pending = any(c["code"] == "close_pending" for c in trace)
        prior_minutes = sum(a["minutes"] for row in journal.records[:prelude]
                            for a in row["event"]["actions"])
        owner_actions = [a["minutes"] for row in goal_records if row["event"]["id"] == 1
                         for a in row["event"]["actions"]]
        result.update(prelude_steps=prelude, prelude_minutes=prior_minutes,
                      close_pending=close_pending,
                      owner_decisions=sum(row["event"]["id"] == 1 for row in goal_records),
                      owner_minutes=sum(owner_actions))
    if include_log:
        result.update(trace=trace, records=journal.records, start=journal.origin)
    return result
