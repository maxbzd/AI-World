"""Independent reconstruction from SQLite JSON, with no access to Sim's Book."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json

DAY = 1440
END = DAY * 90
REASONS = ("choice", "occupied", "ill", "moved", "away", "covered",
           "expired", "switched", "relationship")
REST = ("sleep", "walk", "relax", "series")
KEYS = ("events met clear_met missed future shift_meeting native_meeting_overlap kin_pair "
        "native_overlap module_overlap module_shift submitted declined voluntary accepted "
        "later started done thanked stopped unfulfilled open expired chat chores helper "
        "max_load peak_week peak_jobs rest hobby solo7").split()


def check(ok, why):
    if not ok:
        raise ValueError(why)


def records(fx, kind):
    return [(i, d["record"]) for i, d in fx
            if d["type"] == "life" and d["record"]["change"] == kind]


def marker(fx):
    got = records(fx, "after_work")
    check(len(got) < 2, "duplicate receipt")
    return got[0][1]["receipt"] if got else None


def kind(a):
    p = a["primitive"]
    return p.get("activity", p["kind"])


def minutes(job, day):
    if job == "shifts":
        return 660 if day % 4 < 2 else 0
    if (day + 1) % 7 < 5:
        return {"full_time": 480, "part_time": 240}.get(job, 0)
    return 0


@dataclass(frozen=True, order=True)
class Slot:
    at: int
    end: int
    seq: int
    who: int
    activity: str
    ours: bool
    shift: bool


class Audit:
    def __init__(self):
        self.m = Counter(dict.fromkeys(KEYS, 0))
        self.log = []
        self.people = defaultdict(Counter)
        self.jobs = {}
        self.business = {}
        self.interest = {}
        self.free = defaultdict(set)
        self.served = defaultdict(list)
        self.roles = set()
        self.bookings = set()
        self.laundry = set()
        self.chain = {}
        self.stage = {}
        self.names = {}
        self.slots = defaultdict(list)
        self.load = defaultdict(Counter)
        self.collisions = []
        self.kin = set()
        self.kin_cases = []
        self.notes = []

    def reserve(self, i, at, duration, seq, activity, ours=False):
        if duration <= 0 or at >= END:
            return
        end = min(at + duration, END)
        day = at // DAY
        # R6 exposes daily work minutes, not an exact shift start.
        overlap = any(d * DAY + 540 < end and at < d * DAY + 540 + minutes(self.jobs.get(i), d)
                      and minutes(self.jobs.get(i), d) > 0 for d in range(day, (end-1)//DAY+1))
        self.slots[i].append(Slot(at, end, seq, i, activity, ours, overlap))
        if ours:
            self.m["module_shift"] += overlap
        if activity in ("chores", "chat"):
            self.load[i][day] += end - at
            self.people[i][activity] += end - at
            self.m[activity] += end - at

    def help(self, seq, t, person, mark, fx, work=False):
        e = mark["job"]
        owner, helper, day = e["owner"], e["helper"], e["day"]
        stage, reason = mark["stage"], mark["reason"]
        key = (owner, day)
        check(owner != helper and {owner, helper} <= set(range(1, 8)), "wrong participants")
        expected = helper if stage in ("yes", "no", "start") else owner
        check(person == expected and records(fx, "after_work")[0][0] == person, "wrong speaker")
        check(not any(d["type"] == "cash" for _, d in fx), "unagreed payment")
        credits = [(i, d) for i, d in fx if d["type"] == "relation"]
        expected_credit = [(owner, {"type": "relation", "with": helper, "d": .02})]
        check(credits == (expected_credit if stage == "thanks" else []), "premature reward")
        check(work == (stage == "start"), "invisible labour")
        if not work:
            check(sorted(i for i, d in fx if d["type"] == "remember") == sorted((owner, helper)),
                  "one party did not get the note")
        if stage in ("ask", "yes", "no", "thanks"):
            self.reserve(person, t, 5, seq, "chat", True)
        self.log.append(dict(seq=seq, at=t, id=person, action=stage, to=owner if person == helper
                             else helper, key=list(key), reason=reason, mode=e["mode"]))
        if stage == "ask":
            check(key not in self.chain and t == day*DAY + 1260, "repeated request")
            for i in (owner, helper):
                check((i, day) not in self.roles, "two roles today")
                self.roles.add((i, day))
                check(all(i not in (self.chain[k]["owner"], self.chain[k]["helper"])
                          for k in self.stage), "double assignment")
            self.chain[key] = e
            self.m["submitted"] += 1
        else:
            check(key in self.stage and self.chain[key] == e, "wrong offer or closed")
            prev, since = self.stage[key]
            check(t >= since, "backdated step")
            if stage in ("yes", "no"):
                check(prev == "ask" and t == since + 10, "answer without request")
                self.m["accepted" if stage == "yes" else "declined"] += 1
                self.m["voluntary"] += int(stage == "no" and reason == "choice")
            elif stage == "start":
                check(prev == "yes" and t % DAY == 1280, "work without consent")
                d = t // DAY
                check(day <= d <= day + (2 if e["mode"] == "flex" else 0), "late start")
                check(not any((owner, x) in self.laundry for x in range(day, d+1)),
                      "task already covered")
                check(d not in self.served[helper], "double labour")
                self.served[helper].append(d)
                self.m["started"] += 1
                self.m["later"] += int(d > day)
                self.m["helper"] += 75
                self.people[helper]["helper"] += 75
            elif stage == "done":
                check(prev == "start" and t == since+75, "incomplete session")
                self.m["done"] += 1
            elif stage == "thanks":
                check(prev == "done" and t == since+10, "no completed work")
                self.m["thanked"] += 1
            else:
                check(stage == "stop" and reason in REASONS, "bad terminal state")
                self.m["stopped"] += 1
                if prev in ("yes", "start"):
                    self.m["cancel_" + reason] += 1
                    self.m["expired"] += int(reason == "expired")
        if stage in ("thanks", "stop", "no"):
            self.stage.pop(key)
        else:
            self.stage[key] = stage, t

    def action(self, who, seq, at, a):
        fx = a["effects"]
        name, n = kind(a), a["minutes"]
        tags = marker(fx)
        # Failed attempts matter when choosing a genuinely uneventful week.
        if name in ("start_business", "invest", "seek_funding", "buy_shares", "sell_shares",
                    "discovery", "initiative", "date", "propose", "breakup"):
            self.notes.append((seq, at, who, name))
            if name in ("date", "propose"):
                self.notes.append((seq, at, a["primitive"]["who"], name))
        self.reserve(who, at, n, seq, name, bool(tags))
        if tags:
            check(who in range(1, 8) and a["ok"] and at % DAY == 1280
                  and a["primitive"]["kind"] == "leisure", "unavailable actor/session")
            check(n == {"practice": 90, "walk": 60, "chores": 75}.get(name), "wrong cost")
            sessions = records(fx, "session")
            check(len(sessions) == 1 and sessions[0][0] == who, "wrong worker")
            entry = sessions[0][1]["entry"]
            check((entry["at"], entry["activity"], entry["minutes"]) == (at, name, n),
                  "missing session")
            check(not any(d["type"] in ("cash", "relation") for _, d in fx), "hidden reward")
            if tags["kind"] == "help":
                check(name == "chores" and any(d["type"] == "stat" and d["stat"] == "energy"
                                              and d["d"] == -5 for i, d in fx if i == who),
                      "work was not paid for with time and energy")
                check(entry.get("note") == a["note"] and "75 минут без оплаты" in a["note"]
                      and f"для #{tags['job']['owner']}" in a["note"], "invisible beneficiary")
                self.help(seq, at, who, tags, fx, True)
            else:
                check(tags["kind"] == "personal", "unknown receipt")
                self.m["own_" + name] += 1
        if a["ok"] and at < END:
            p = a["primitive"]
            if name == "meet" and any(i == p["who"] and d["type"] == "remember" for i, d in fx):
                self.reserve(p["who"], at + (n-90)//2, 90, seq, "visit_host")
                self.m["visits"] += 1
            elif name == "say":
                self.reserve(p["to"], at, n, seq, "listen")
            elif name == "party":
                for i, d in fx:
                    if i != who and d["type"] == "remember":
                        self.reserve(i, at, n, seq, "party_guest")
            elif name == "host_event":
                for i, d in fx:
                    if i != who and d["type"] == "relation" and d["with"] == who:
                        self.reserve(i, at, n, seq, "attendee")
            elif name in ("date", "propose", "breakup"):
                for _, d in fx:
                    if d["type"] in ("couple", "uncouple"):
                        self.reserve(d["with"], at, n, seq, "other")
            amount = min(n, END-at)
            subj = a["primitive"].get("subject")
            if name == "chores" and (not tags or tags["kind"] != "help"):
                self.laundry.add((who, at//DAY))
            if name in REST:
                self.people[who]["rest"] += amount
                self.m["rest"] += amount
            if name == "practice" and subj and subj == self.interest.get(who):
                self.people[who]["hobby"] += amount
                self.m["hobby"] += amount
                self.free[who].add(at//DAY)
            if name == "invite":
                for i, c in records(fx, "calendar"):
                    b = c["booking"]
                    if b and b["host"] == i:
                        key = b["when"], frozenset((i, b["guest"]))
                        check(key not in self.bookings, "duplicate appointment")
                        self.bookings.add(key)
            if not tags or tags["kind"] != "help":
                self.log.append(dict(seq=seq, at=at, id=who, action=name, n=n,
                                     subject=subj, note=a["note"], own=bool(tags),
                                     work=minutes(self.jobs.get(who), at//DAY)))
        self.update(seq, at, fx)

    def update(self, seq, t, effects):
        for i, d in effects:
            op = d["type"]
            if op == "parent":
                self.kin.add(frozenset((i, d["parent"])))
            if op == "couple" and frozenset((i, d["with"])) in self.kin:
                self.m["kin_pair"] += 1
                self.kin_cases.append(dict(seq=seq, at=t, id=i, to=d["with"]))
            if op in ("move_city", "quit", "employ", "set_job", "mobilize") or (
                    op == "convict" and d["prison_months"]):
                self.business.pop(i, None)
                self.jobs[i] = "full_time" if op in ("employ", "mobilize") or d.get("profession") else None
                if op == "employ":
                    self.business[i] = d["business"]
            if op in ("found_business", "couple", "uncouple", "discovery", "initiative",
                      "pilot", "start_work", "set_job", "employ", "quit", "move_city"):
                self.notes.append((seq, t, i, op))
                if op in ("couple", "uncouple"):
                    self.notes.append((seq, t, d["with"], op))

    def ingest(self, seq, t, e):
        i, op = e.get("id"), e["type"]
        self.m["events"] += 1
        if op == "born":
            self.names[i] = e["name"]
            self.jobs[i] = (e.get("occupation") or {}).get(
                "schedule", "full_time" if e.get("profession") else None)
        elif op == "portrait":
            h = e["portrait"]["daily_life"]["hobbies"]
            self.interest[i] = h[0] if h else None
        elif op == "status_lost":
            self.jobs[i] = None
        elif op == "business_closed":
            for actor, b in list(self.business.items()):
                if b == i:
                    self.jobs[actor] = None
                    self.business.pop(actor)
        elif op == "action_resolved":
            for a in e["actions"]:
                self.action(i, seq, t, a)
                t += a["minutes"]
        elif op == "effects":
            fx = e["effects"]
            mark = marker(fx)
            if mark:
                self.help(seq, t, i, mark, fx)
            if e["cause"] == "Встреча":
                pair = records(fx, "calendar")
                check(len(pair) == 2, "incomplete meeting")
                (a, x), (b, y) = pair
                check(a == y["other"] and b == x["other"] and x["attended"] == y["attended"]
                      and x["failed"] == y["failed"] != x["attended"], "attendance mismatch")
                self.bookings.remove((t, frozenset((a, b))))
                if x["attended"]:
                    self.m["met"] += 1
                    for who, other in [(a, b), (b, a)]:
                        self.reserve(who, t, 90, seq, "meeting")
                        self.log.append(dict(seq=seq, at=t, id=who, action="meeting", to=other, n=90))
                else:
                    self.m["missed"] += 1
            self.update(seq, t, fx)
        elif op == "god":
            raise ValueError("no interventions in the measured series")

    def finish(self):
        m = self.m
        m["future"] = len(self.bookings)
        check(all(t > END for t, _ in self.bookings), "meeting due with no verdict")
        bad_meetings, shifts = set(), set()
        for i, intervals in self.slots.items():
            xs = sorted(intervals)
            for k, a in enumerate(xs):
                if a.activity == "meeting" and a.shift:
                    shifts.add(a.seq)
                for b in xs[k+1:]:
                    if b.at >= a.end:
                        break
                    m["module_overlap" if a.ours or b.ours else "native_overlap"] += 1
                    self.collisions.append([vars(a), vars(b)])
                    for x in (a, b):
                        if x.activity == "meeting":
                            bad_meetings.add(x.seq)
            load = self.load[i]
            m["peak_week"] = max(m["peak_week"], max(
                (sum(load[d+x] for x in range(7)) for d in load), default=0))
            m["max_load"] = max(m["max_load"], sum(load.values()))
            self.people[i]["load"] = sum(load.values())
        for days in self.served.values():
            for d in days:
                m["peak_jobs"] = max(m["peak_jobs"], sum(d <= x < d+7 for x in days))
        m["solo7"] = int(len(self.free[7]) >= 2)
        m["shift_meeting"] = len(shifts)
        m["native_meeting_overlap"] = len(bad_meetings)
        m["clear_met"] = m["met"] - len(shifts | bad_meetings)
        m["open"] = sum(stage in ("yes", "start") for stage, _ in self.stage.values())
        m["unfulfilled"] = m["accepted"] - m["done"]
        check(m["unfulfilled"] == m["open"] + sum(n for key, n in m.items()
                                                   if key.startswith("cancel_")), "lost promise")
        check(m["peak_jobs"] <= 2, "helper cap")
        check(m["module_overlap"] == m["module_shift"] == 0, "overbooked")
        return m


def audit(events):
    a = Audit()
    for seq, t, data in events:
        a.ingest(seq, t, json.loads(data))
    a.finish()
    return a
