"""An independent ledger built only from resolved R6 actions and transfers."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "world-v5/56-demand"))
from trace56 import Point, Step, Death, require, crosscheck, closing_db, PACK_HASH

DAY = 1440
PEOPLE = 32
DAYS = 180
END = DAYS * DAY
ORDER = {"routine", "offer", "accept", "counter", "revise", "deliver", "pay", "cancel"}
CLOSED = {"cancelled", "paid", "expired", "bereaved"}
# Independent manual labels for the small vocabulary, not a language model.
QUESTIONS = {
    "skill": ("Где в районе можно освоить ремесло?",
              "Какое задание вам доверили на первом занятии?",
              "В какие дни мастер принимает новичков?",
              "Что помогло наверстать пропущенный урок без доплаты?"),
    "fitness": ("Откуда начинается ваш пеший маршрут?",
                "Сколько минут занимает весь круг?",
                "В какое время на дорожке меньше людей?",
                "Где сойти с круга пораньше, если не хватает сил?"),
    "friends": ("Где соседи собираются вместе?",
                "С каких слов вы начали первый разговор?",
                "Как часто повторяются встречи?",
                "К кому обратиться, если прийти одному неловко?"),
}
BASE = "Почему вы выбрали наш район? Какое место уже стало любимым? Чего пока не хватает рядом с домом?"


def label(text):
    """Infer operation from the actual artifact, not the brief, speaker or title."""
    if text == BASE:
        return ("generic", False, 0)
    match = re.fullmatch(r"По неделям \(₴\): ([1-9]\d*); ([1-9]\d*); ([1-9]\d*); ([1-9]\d*)", text)
    if match:
        a, b, c, d = map(int, match.groups())
        require(b == c == d and a in (b, 2*b), "unknown schedule")
        return ("cash", a > b, a + b + c + d)
    items = re.findall(r"[^?]+\?", text)
    require("".join(items) == text and len(items) == 3, "extra or missing content")
    for goal, (first, second, even, late) in QUESTIONS.items():
        for behind, third in enumerate((even, late)):
            if {x.strip() for x in items} == {first, second, third}:
                return (goal, bool(behind), 0)
    raise ValueError("unclassified submission")


def signature(req):
    if not req:
        return ("generic", False, 0)
    return req["metric"], req["behind"], req["reserve"]


def read(db_path, seed):
    journal, roster = hashlib.sha256(), hashlib.sha256()
    born, actions, intents = set(), [], {}
    events = paydays = 0
    with closing_db(db_path) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "corrupt db")
        require(db.execute("select count(*) from llm_calls").fetchone() == (0,), "unexpected call")
        require(db.execute("select value from meta where key='now'").fetchone() == (str(END),), "days")
        for seq, t, kind, who, raw in db.execute(
                "select seq,t,kind,subject,payload from events order by seq"):
            events += 1
            item = json.loads(raw)
            require(seq == events and kind == item["type"] and kind != "god", "journal")
            journal.update(json.dumps([seq, t, kind, who, raw], separators=(",", ":")).encode()+b"\n")
            if seq == 1:
                require(kind == "world_created" and item["residents"] == PEOPLE
                        and item["seed"] == seed and item["start"] == 0
                        and item["pack_hash"] == PACK_HASH and item["pack"] == "kyiv-2019", "input")
            if kind == "born" and t == 0:
                born.add(item["id"])
                roster.update(raw.encode() + b"\n")
            if kind == "payday":
                paydays += 1
            if kind == "died":
                actions.append(Death(Point(seq, 0, t), who))
            if kind == "action_resolved":
                require(item["id"] == who, "actor")
                intents[seq] = item["intent"]
                actions.extend(Step(Point(seq, i, t), who, a) for i, a in enumerate(item["actions"]))
        crosscheck(db, actions)
    require(len(born) == PEOPLE, "roster")
    return dict(seed=seed, roster=roster.hexdigest(), journal=journal.hexdigest(),
                events=events, paydays=paydays), actions, intents


@dataclass
class Deal:
    key: int
    buyer: int
    worker: int
    req: dict | None
    source: int | None
    offer: Point
    proposer: int
    due: int
    phase: str = "offered"
    fee: int = 250
    days: int = 10
    entries: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    revision: bool = False
    paid: Point | None = None
    accepted: Point | None = None
    submitted: Point | None = None
    stopped: Point | None = None

    @property
    def family(self):
        return "reserve" if signature(self.req)[0] == "cash" else "interview"

    def record(self, step, intent, count):
        p, who, point = step.p, step.who, step.point
        op, at = p["op"], point.minute
        require(self.phase not in CLOSED and who in (self.worker, self.buyer), "closed or third party")
        entry = dict(seq=point.seq, minute=at, by=who, op=op, why=intent)
        late = at >= self.due
        if late:
            require(self.phase != "offered", "expired negotiation")
            require(not self.req or op == "cancel", "typed step outside deadline")
            count["late_" + self.phase] += 1
        if op != "pay":
            mails = [(i, e["to"], e["text"]) for i, e in step.effects if e["type"] == "message"]
            other = self.worker if who == self.buyer else self.buyer
            require(not step.cash and len(mails) == 1 and mails[0][:2] == (who, other), "mail")
            msg = mails[0][2]
            require(re.search(r"№(\d+)", msg)[1] == str(self.key), "mail id")
        minutes = step.action["minutes"]
        require(minutes > 0, "free action")
        count["worker_min" if who == self.worker else "buyer_min"] += minutes
        if op in ("routine", "offer"):
            require(who == self.buyer != self.worker, "self order")
            require(f"за {self.fee} ₴, срок {self.days} дн." in msg, "initial terms")
            entry["message"] = msg
        elif op in ("accept", "counter"):
            require(self.phase == "offered" and self.proposer != who, "consent")
            if op == "counter":
                self.fee, self.days, self.proposer = p["fee"], p["days"], who
                self.due = at + 14 * DAY
            else:
                self.accepted, self.phase, self.due = point, "working", at + self.days * DAY
            entry.update(fee=self.fee, days=self.days)
        elif op == "deliver":
            require(self.phase == "working" and who == self.worker and minutes >= 60, "delivery")
            require(msg.endswith(" " + p["text"]) and p["text"] not in self.texts, "duplicate or clipped")
            self.submitted = self.submitted or point
            self.texts.append(p["text"])
            entry.update(result=p["text"], matches=label(p["text"]) == signature(self.req))
            if not entry["matches"]:
                count["mismatch"] += 1
            if self.revision:
                count["redelivered"] += 1
            self.phase, self.due = "delivered", at + 7 * DAY
        elif op == "revise":
            require(self.phase == "delivered" and who == self.buyer and not self.revision, "second revision")
            require(label(self.texts[-1]) != signature(self.req) and msg.endswith(p["feedback"]), "revision")
            self.revision, self.phase, self.due = True, "working", at + self.days * DAY
            entry["feedback"] = p["feedback"]
        elif op == "cancel":
            require(who == self.worker or self.phase == "offered" or
                    (self.phase == "working" and late) or (self.req and self.phase == "delivered"), "cancel")
            count["reject_" + self.phase] += 1
            count["buyer_cancel" if who == self.buyer else "worker_cancel"] += 1
            self.phase, self.stopped = "cancelled", point
        elif op == "pay":
            require(self.phase == "delivered" and who == self.buyer and not self.paid, "sale")
            require(label(self.texts[-1]) == signature(self.req), "wrong result paid")
            amount = self.fee * 100
            require(amount > 0 and minutes == 10 and
                    step.cash == sorted([(who, -amount), (self.worker, amount)]), "money")
            entry["cash_minor"] = step.cash
            count["fees"] += self.fee
            count["paid_" + self.family] += 1
            count["paid_after_revision"] += int(self.revision)
            self.paid, self.phase = point, "paid"
        self.entries.append(entry)
        count["offer" if op == "routine" else op] += 1


def follow_up(d, steps, count):
    """Search for execution of a concrete operation. Never credit title matches."""
    month = d.paid.minute + 28 * DAY
    count["full_followup"] += month <= END
    later = [s for s in steps if isinstance(s, Step) and s.who == d.buyer and
             s.action["ok"] and d.paid.before(s.point) and s.point.minute <= month]
    kinds = {"skill": {"study"}, "fitness": {"exercise"}, "friends": {"socialize"},
             "cash": {"job_search", "work_extra"}}[d.req["metric"]]
    count["later_related"] += any(s.p["kind"] == "spend_time" and s.p["activity"] in kinds
                                  for s in later)
    if d.family == "reserve":
        targets = [100 * int(n) for n in d.texts[-1].split(": ")[1].split("; ")]
        actual = [[] for _ in targets]
        for s in later:
            week = (s.point.minute - d.paid.minute - 1) // (7 * DAY)
            actual[week].extend(e["amount_minor"] for who, e in s.effects
                                if who == d.buyer and e["type"] == "deposit_move"
                                and e["amount_minor"] > 0)
        count["deposit_weeks_matching"] += sum(n in posted for n,posted in zip(targets,actual))
        count["full_schedule"] += all(n in posted for n,posted in zip(targets,actual))
    else:
        questions = set(q.strip() for q in re.findall(r"[^?]+\?", d.texts[-1]))
        count["question_reused"] += any(
            s.p["kind"] in ("say", "message") and s.p["to"] not in (d.worker, d.buyer)
            and any(q in s.p["text"] for q in questions) for s in later)


def audit(steps, intents):
    count, goals, deals = Counter(), {}, {}
    for s in steps:
        if isinstance(s, Death):
            for d in deals.values():
                if s.who in (d.buyer, d.worker) and d.phase not in CLOSED:
                    if d.phase == "offered" and s.point.minute >= d.due:
                        d.phase = "expired"
                    else:
                        d.phase, d.stopped = "bereaved", s.point
            continue
        count["primitives"] += 1
        if s.p["kind"] != "society":
            continue
        p, actor, t = s.p, s.who, s.point
        op = p["op"]
        require(op != "commission", "unexpected club commission")
        if not s.action["ok"]:
            if op in ORDER:
                require(not s.cash, "rejected transfer")
                count["failed_" + op] += 1
            continue
        if op == "strategy":
            goals[actor] = (p["metric"], t)
        if op not in ORDER:
            continue
        if op in ("routine", "offer"):
            req, source = None, None
            if op == "routine":
                req = p["request"]
                goal, created = goals[actor]
                require((goal, created.minute) == (req["metric"], req["since"])
                        and created.seq < t.seq and created.minute <= t.minute, "goal link")
                source = created.seq
            key = len(deals) + 1
            deals[key] = Deal(key, actor, p["to"], req, source, t, actor, t.minute + 14 * DAY)
        else:
            key = p["deal"]
        deals[key].record(s, intents[t.seq], count)
    jobs = list(deals.values())
    for d in jobs:
        if d.phase not in CLOSED and END >= d.due:
            if d.phase == "offered":
                d.phase = "expired"
            else:
                count["late_" + d.phase] += 1
        count["end_" + d.phase] += 1
        if not d.paid:
            continue
        prior = [j for j in jobs if j.paid and j.paid.before(d.offer)
                 and (j.buyer,j.worker,j.family) == (d.buyer,d.worker,d.family)]
        count["repeat_paid"] += bool(prior)
        count["exact_repeat_paid"] += any(signature(j.req) == signature(d.req) for j in prior)
        # Trace a stricter candidate than "later spoke about the same topic":
        # an independent task for a third person already open before this offer.
        active = [j for j in jobs if j.worker == d.buyer and j.buyer != d.worker
                  and j.accepted and j.accepted.before(d.offer)
                  and d.paid.minute < j.accepted.minute + j.days * DAY
                  and all(not a or d.paid.before(a) for a in (j.stopped, j.submitted))]
        count["existing_other_job"] += bool(active)
        count["other_family"] += any(j.family != d.family for j in active)
        if d.req:
            follow_up(d, steps, count)
    return dict(count), jobs


def swaps(jobs, checker):
    # All ordered paid-donor x issued-customer pairs, including positive
    # controls. None of the parties' identifiers are passed to the checker.
    lines, expected = [], []
    for donor in jobs:
        if not donor.paid:
            continue
        for receiver in jobs:
            actual = donor.texts[-1]
            match = label(actual) == signature(receiver.req)
            group = ("positive" if match else
                     "within" if receiver.family == donor.family else "across")
            lines.append(json.dumps([receiver.req, actual], ensure_ascii=False))
            expected.append((group,match))
    require(lines, "no paid donor")
    results = subprocess.run([str(checker)], input="\n".join(lines)+"\n", text=True,
                             capture_output=True, check=True, timeout=120).stdout.splitlines()
    require(len(results) == len(expected), "truncated checks")
    for got, (_, truth) in zip(results, expected):
        require(got == ("true" if truth else "false"), "incorrect compatibility classification")
    return dict(Counter(kind for kind,_ in expected))
