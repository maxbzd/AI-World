"""A daily household ledger *outside* R6. Commands still go through R6's Judge."""
from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256

from engine import DAY, length, require

ADULTS = range(1, 8)
TASK = {"home": "разобрать бельё", "school": "собрать материалы для школы",
        "care": "подготовить ужин для старшего родственника"}
OFFSET = 21 * 60


def draw(*keys):
    # Named decisions, not a random stream advanced by unrelated actions.
    return int.from_bytes(sha256(repr(keys).encode()).digest()[:8], "big") / 2**64


def local(p):
    return p["alive"] and p["available"] and p["age"] >= 18 and not p["away"]


def address(p):
    return p["city"], p["district"]


def tie(people, a, b):
    def opinion(i, j):
        return people[i]["bonds"].get(str(j), 0)
    return min(opinion(a, b), opinion(b, a))


def spare(w, actor):
    p = w.people[actor]
    child = any(w.people[c]["alive"] and w.people[c]["age"] < 18
                for c in p["children"] if c in w.people)
    # Floors, never credited as observed rest. A shift + child care leaves 15 min.
    return (DAY - 480 - 120 - 75 - p["work"][0] - 150 * p["study"] - 90 * child
            - w.log.used(w.at // DAY, actor))


def room(w, actor, minutes, session=True, lag=0):
    p = w.people[actor]
    start = w.at + lag
    end = start + minutes
    if (not local(p) or p["pending"] or spare(w, actor) < minutes
            or w.log.busy(actor, start, minutes) or end > (w.at // DAY + 1) * DAY):
        return False
    if session and p["last"] is not None and start - p["last"] < DAY:
        return False
    if p["booking"] and p["booking"]["when"] < end and p["booking"]["when"] + 90 > start:
        return False
    # A reply may wake us mid-session. Guard the return leg, too (R6: ≥30 min).
    if any(q["wake"] is not None and w.at < q["wake"] < end - 30 and actor in q["unread"]
           for q in w.people.values()):
        return False
    return not any(t is not None and w.at < t < end for t in [p["wake"], *p["deadlines"]])


def plan(seed, day, actor, p):
    if not local(p):
        return "away"
    if p["energy"] < 20 or p["health"] < 25 or p["fatigue"] >= 75:
        return "quiet"
    # Two preferred evenings a week plus spontaneous choices; shifts still cost time.
    # Do not lock the same people out by aligning their timetable with the chore roster.
    slot = (day + int(7 * draw(seed, actor, day // 14, "personal"))) % 7
    if p["interest"] and (slot in (0, 3)
                          or draw(seed, day, actor, "hobby") < .08):
        return "practice"
    if slot in (1, 5) or draw(seed, day, actor, "air") < .09:
        return "walk"
    return "free"


@dataclass
class Duty:
    day: int
    owner: int
    kind: str
    for_id: int
    helper: int = 0
    address_book: dict = field(default_factory=dict)
    steps: list = field(default_factory=list)

    @property
    def key(self):
        return f"57/{self.day}-{self.owner}-{self.kind}-{self.for_id}"

    def note(self, stage, at, seq=None):
        require(not any(s == stage for s, _, _ in self.steps), "repeated stage")
        self.steps.append((stage, at, seq))

    @property
    def status(self):
        return self.steps[-1][0] if self.steps else None

    def still_needed(self, w):
        if self.day != w.at // DAY:
            return "expired"
        if any(address(w.people[i]) != city for i, city in self.address_book.items()):
            return "moved"
        if not local(w.people[self.owner]):
            return "away"
        if self.kind == "home" and (self.day, self.owner) in w.log.native_chores:
            return "covered"
        p = w.people[self.for_id]
        if not p["alive"] or p["away"]:
            return "away"
        if address(p) != address(w.people[self.owner]):
            return "moved"
        if self.kind == "school" and (p["age"] >= 18 or self.owner not in p["parents"]):
            return "withdrawn"
        if self.kind == "care" and self.for_id not in w.people[self.owner]["parents"]:
            return "withdrawn"
        return None


def calendar_for(seed, day):
    phase = (seed + day) % 7
    owner = phase + 1
    tasks = [Duty(day, owner, "home", owner)]
    if phase == 3:
        tasks.append(Duty(day, 2, "care", 4))
    if phase == 5:
        tasks.append(Duty(day, 2, "school", 8))
    return tasks


class Ledger:
    def __init__(self):
        self.book = {}
        self.obligations = set()
        self.served = defaultdict(list)
        self.asked = defaultdict(list)
        self.meetings = {}

    def add(self, task):
        identity = task.day, task.kind, task.for_id
        require(identity not in self.obligations and task.status is None, "duplicate obligation")
        self.obligations.add(identity)
        self.book[task.key] = task

    def allowed(self, day, actor):
        days = self.served[actor]
        return day not in days and sum(day - 6 <= d <= day for d in days) < 2

    def settle(self, task, at, seq):
        require(task.status == "accepted" and self.allowed(task.day, task.helper)
                and at // DAY == task.day, "unconfirmed or repeated fulfilment")
        task.note("done", at, seq)
        self.served[task.helper].append(task.day)


class Evening:
    def __init__(self, w, ledger, arm, shared_evenings=False):
        self.shared_evenings = shared_evenings
        self.w, self.ledger, self.arm = w, ledger, arm
        self.day = w.at // DAY
        self.tasks = calendar_for(w.seed, self.day)
        self.taken = {t.owner for t in self.tasks}
        self.plans = {i: plan(w.seed, self.day, i, w.people[i]) for i in ADULTS}
        for task in self.tasks:
            ledger.add(task)
            task.address_book = {i: address(w.people[i]) for i in (task.owner, task.for_id)}

    def eligible(self, owner, i):
        w = self.w
        return (i != owner and local(w.people[i]) and local(w.people[owner])
                and address(w.people[i]) == address(w.people[owner])
                and tie(w.people, owner, i) > 0
                and self.ledger.allowed(self.day, i))

    def candidate(self, task):
        w, owner = self.w, task.owner
        choices = [i for i in ADULTS if i not in self.taken and i != task.for_id
                   and self.eligible(owner, i) and room(w, i, 5, session=False, lag=10)
                   and self.plans[i] == "free"
                   and room(w, i, 75, lag=20) and spare(w, i) >= 80
                   and not any(d >= self.day - 2 for d in self.ledger.asked[owner, i])]

        def rank(i):
            relation = tie(w.people, owner, i)
            lots = draw(w.seed, task.key, i, "tie")
            if self.arm == "D":
                # Recent labour, today's actual spare time, then mutual closeness.
                recent = sum(d >= self.day - 6 for d in self.ledger.served[i])
                return recent, -spare(w, i), -relation, lots
            return -relation, lots

        return min(choices, key=rank, default=None)

    def text(self, task, stage, text, failure):
        sender, target = task.owner, task.helper
        if stage not in ("asked", "thanked"):
            sender, target = target, sender
        w = self.w
        if not (local(w.people[target]) and room(w, sender, length(
                {"activity": "message", "text": text}), session=False)):
            task.note(failure, w.at)
            return
        seq, ok = w.play(sender, f"{task.key}/{stage}", activity="message",
                         who=target, text=text)
        task.note(stage if ok else failure, w.at, seq)

    def offer(self, task):
        w = self.w
        if stop := task.still_needed(w):
            task.note(stop, w.at)
            return
        if self.arm == "A":
            task.note("stock", w.at)
            return
        i = task.owner
        if self.plans[i] == "free" and room(w, i, 75, lag=20):
            task.note("self", w.at)
            return
        if self.arm == "B" or self.plans[i] == "quiet":
            task.note("unfilled", w.at)
            return
        task.note("intent", w.at)
        helper = self.candidate(task)
        if not helper:
            task.note("nobody", w.at)
            return
        task.helper = helper
        self.taken.add(helper)
        task.address_book[helper] = address(w.people[helper])
        self.text(task, "asked", f"Сегодня не успеваю. Можешь {TASK[task.kind]}?",
                  "not_sent")
        if task.status == "asked":
            self.ledger.asked[i, helper].append(self.day)

    def check_again(self, task):
        w = self.w
        stop = task.still_needed(w)
        if not stop and task.helper and not self.eligible(task.owner, task.helper):
            stop = "unavailable"
        if stop:
            task.note(stop, w.at)
        return not stop

    def reply(self, task):
        if task.status != "asked" or not self.check_again(task):
            return
        w, i = self.w, task.helper
        p = w.people[i]
        if (self.plans[i] != "free" or not room(w, i, 75, lag=10)
                or spare(w, i) < 75 + 5):
            self.text(task, "busy", "На сегодня у меня уже есть планы.", "no_reply")
            return
        willingness = (.11 + .42 * p["agree"] + .24 * p["bonds"][str(task.owner)]
                       + .002 * p["mood"])
        if draw(w.seed, task.key, i, "consent") >= willingness:
            self.text(task, "declined", "Нет, на этот раз откажусь. Хочу вечер для себя.",
                      "no_reply")
            self.plans[i] = "quiet"
            return
        self.text(task, "accepted", f"Хорошо, могу {TASK[task.kind]} сегодня.", "no_reply")

    def finish(self, task):
        if task.status not in ("self", "accepted") or not self.check_again(task):
            return
        w, i = self.w, task.helper or task.owner
        if not room(w, i, 75) or plan(w.seed, self.day, i, w.people[i]) != "free":
            task.note("cancelled", w.at)
            return
        seq, ok = w.play(i, task.key + "/work", activity="chores")
        if not ok:
            task.note("failed", w.at, seq)
        elif task.helper:
            self.ledger.settle(task, w.at, seq)
        else:
            task.note("own", w.at, seq)

    def thanks(self, task):
        if task.status == "done":
            self.text(task, "thanked", f"Спасибо за то, что получилось {TASK[task.kind]}!",
                      "no_thanks")

    def possible_meetings(self):
        w = self.w
        if self.day >= 56 or (not self.shared_evenings and (self.day + w.seed) % 3):
            return []

        def possible(i):
            p = w.people[i]
            # R6 may book at 18:00 in 2 or 4 days; check both alternatives.
            if self.shared_evenings:
                # The visit is not tonight. The guest can keep their own hobby.
                # Cap invitations involving either party, even declined invitations.
                if any(i in q["pair"] and q["status"] == "sent" and day > self.day - 7
                       for day, q in self.ledger.meetings.items()):
                    return False
                willing = self.plans[i] != "quiet"
            else:
                willing = self.plans[i] == "free"
            # Someone who did only their own chores can still receive an invitation.
            busy = i in self.taken
            if self.shared_evenings:
                busy = any(i in (t.owner, t.helper) and t.helper for t in self.tasks)
            return (not busy and willing and local(p)
                    and p["booking"] is None and not p["pending"]
                    and all(p["work"][d] <= 480 and (self.day + d) % 7 != p["weekly"]
                            for d in (2, 4)))

        pool = [i for i in ADULTS if possible(i)]
        return [(i, j) for i in pool for j in pool if i != j and i not in self.taken and self.plans[i] == "free"
                 and tie(w.people, i, j) > 0
                 and address(w.people[i]) == address(w.people[j])
                 and room(w, i, 10) and room(w, j, 10, session=False)]

    def consider_meeting(self):
        w = self.w
        if pairs := self.possible_meetings():
            def company(pair):
                i, j = pair
                score = w.people[i]["social"] + draw(w.seed, self.day, pair, "company")
                if self.shared_evenings:
                    score += tie(w.people, i, j) + w.people[j]["social"]
                return score

            i, j = max(pairs, key=company)
            self.ledger.meetings[self.day] = dict(pair=(i, j), address=address(w.people[i]),
                                                  status="planned")

    def cancel_meeting(self):
        # This is only a local intention. Never erase a calendar entry already in R6.
        proposal = self.ledger.meetings.get(self.day)
        if proposal and proposal["status"] == "planned":
            proposal["status"] = "cancelled"

    def invite(self):
        w = self.w
        proposal = self.ledger.meetings.get(self.day)
        if not proposal or proposal["status"] != "planned":
            return
        i, j = proposal["pair"]
        if (i, j) not in self.possible_meetings() or address(w.people[i]) != proposal["address"]:
            self.cancel_meeting()
            return
        seq, ok = w.play(i, f"57/{self.day}/invite", activity="invite", who=j,
                         text="вечерняя прогулка в парке")
        proposal.update(seq=seq, status="sent" if ok else "failed")

    def run(self):
        w = self.w
        start = self.day * DAY + OFFSET
        for task in self.tasks:
            self.offer(task)
        if self.arm == "A":
            return
        self.consider_meeting()
        w.advance(start + 10)
        for task in self.tasks:
            self.reply(task)
        w.advance(start + 20)
        for task in self.tasks:
            self.finish(task)
        for i, action in self.plans.items():
            if action in ("walk", "practice"):
                choice = {"activity": action}
                if action == "practice":
                    choice["subject"] = w.people[i]["interest"]
                if room(w, i, length(choice)):
                    w.play(i, f"57/{self.day}/{i}/{action}", **choice)
        w.advance(start + 115)
        for task in self.tasks:
            self.thanks(task)
        self.invite()
