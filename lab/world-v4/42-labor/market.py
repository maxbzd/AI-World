"""Incremental service desks on day-180 snapshots. No mutations to the engine."""
from collections import Counter
from dataclasses import dataclass
from hashlib import blake2b
from book import Book
from facts import require, role, recent_seekers


def draw(seed, *keys):
    # No variant or iteration number in the key. Extra interviews do not move the economy.
    return int.from_bytes(blake2b(str((seed, *keys)).encode(), digest_size=8).digest(), "big") % 10000


@dataclass(frozen=True)
class Desk:
    id: int
    city: str
    district: str
    field: str
    base: int           # gross pay per four weeks, 2019 kopiykas
    seats: int
    cash: int           # incremental budget; excludes a month of existing payroll
    revenue: int        # last reported month; zero can also mean no settled month yet


@dataclass
class Contract:
    worker: int
    travel: int
    limit: int
    lessons: int
    guarantee: int = 12
    bottlenecks: int = 0
    specialist: bool = False


def actual_desks(x):
    result = []
    for f in x["firms"]:
        seats = f["target"] - len(f["staff"])
        if seats <= 0:
            continue
        skill = {"food_venue": "cooking", "manufacturing": "engineering",
                 "hardware_maker": "engineering", "software_startup": "engineering",
                 "online_store": "operations"}.get(f["kind"], "service")
        result.append(Desk(f["id"], f["city"], f["district"], skill, f["base"], seats,
                           max(0, f["cash"] - sum(f["staff"].values())), f["revenue"]))
    return result


def restaurants(x, count):
    """Controlled demand shock. These are not businesses opened by residents."""
    base = x["food_base"]
    return [Desk(9000+i, "kyiv", "podilskyi", "cooking", base, 1, 5*base, 6*base)
            for i in range(count)]


def candidates(x):
    owners = {f["owner"] for f in x["firms"]}
    recent = recent_seekers(x)
    return {p["id"]: p for p in x["residents"]
            if p["id"] not in owners and p["available"] and p["age"] >= 18 and not p["student"]
            and (role(p) == "outside_proxy" or
                 (role(p) in {"jobless_label", "unknown"} and p["id"] in recent
                  and p["wage"] == 0))}


def hours(p):
    return {"part_time": 1200, "shifts": 2310}.get(p["schedule"], 2400)


def fit(p, desk):
    return p["skills"][desk.field] + (10 if p["field"] == desk.field else 0)


def terms(p, desk, gross, variant):
    """Offer or a reason. A name cannot by itself confer qualification."""
    if p["city"] != desk.city:
        return "location"
    commute = 150 if p["district"] == desk.district else 450  # round trips over five days
    limit = 2700 if p["family"] else 3000
    if p["schedule"] == "part_time":
        limit = min(limit, 1650)
    if 2400 + commute > limit:
        return "hours"
    short = (36 if desk.field in {"cooking", "engineering"} else 32) - fit(p, desk)
    if short > (9 if variant == "C" else 0):
        return "skills"
    # Preserve hourly earning power at the last external workplace, including travel.
    if role(p) == "outside_proxy":
        if 4 * gross * (hours(p) + 150) * 100 < p["wage"] * (2400 + commute) * 105:
            return "price"
    return Contract(p["id"], commute, limit, 2 if short > 0 else 0)


def market(x, variant, desks=None, weeks=12, new_trade=True, trace=None):
    require(variant in ("A", "B", "C") and 0 < weeks <= 12, "bad policy")
    seed = x["seed"]
    desks = actual_desks(x) if desks is None else desks
    require(len(desks) == len({d.id for d in desks}), "duplicate firm")
    require(all(d.seats > 0 and d.base > 0 for d in desks), "bad vacancy")
    people = candidates(x)
    book = Book({d.id: d.cash for d in desks}, x["net_bp"])
    ordinary = {i for i, p in people.items() if role(p) == "outside_proxy"}
    for rid in sorted(ordinary):
        book.hire(0, rid, "outside", (people[rid]["wage"] + 2) // 4)
    stats = Counter()
    seats = {(d.id, j) for d in desks for j in range(d.seats)}
    vacant_for = dict.fromkeys(seats, 0)
    occupied = {}
    failed = set()
    cooling = {}
    ever_trained = set()
    hired = set()
    special = set()
    exits = set()
    def record(*args):
        if trace is not None:
            trace.append(list(args))

    for week in range(weeks):
        # Resign before the next work period, never after its hours have accrued.
        for slot, c in list(occupied.items()):
            if draw(seed, "exit", week, c.worker, slot) < 65:
                book.end(week, c.worker, slot[0])
                del occupied[slot]
                exits.add(c.worker)
                cooling[c.worker, slot[0]] = week + 4
                record(week, "exit", slot, c.worker)
                stats["separations"] += 1
        interviewed = set()
        for d in sorted(desks, key=lambda a: (draw(seed, "order", week, a.id), a.id)):
            fid = d.id
            slots = [(fid, j) for j in range(d.seats)]
            # Sales opportunity depends on the starting firm's turnover, not treatment.
            volume = min(8, d.revenue // max(1, d.base * d.seats))
            demand = d.seats * (5 + volume) + draw(seed, "orders", week, fid) % (d.seats + 1)
            stats["demand"] += demand
            fixed = max(1, d.base * d.seats // 25)
            trainer_fee = d.base // 32
            team = [occupied[k] for k in slots if k in occupied]
            reserve = fixed + sum(book.jobs[c.worker][1] + (trainer_fee if c.lessons else 0)
                                  for c in team)
            if fid not in failed and book.cash[fid] < reserve:
                # Insolvent *desk*, not an assertion that the existing company went bankrupt.
                failed.add(fid)
                stats["insolvent"] += 1
                for k in slots:
                    if k in occupied:
                        c = occupied.pop(k)
                        book.end(week, c.worker, fid)
                        exits.add(c.worker)
                        stats["separations"] += 1
                        record(week, "layoff", k, c.worker)
            if fid in failed:
                stats["vacant"] += d.seats
                continue

            # Each new seat needs its *own* 12-week assurance. Keep the unused
            # commitments of previous hires, not only this week's payroll.
            pledged = fixed + sum(c.guarantee * book.jobs[c.worker][1] +
                                  c.lessons * trainer_fee for c in team)
            # One interview per seat and person per week. A refusal cannot be retried
            # immediately by a different seat, or at the same employer for four weeks.
            for k in slots:
                if k in occupied:
                    continue
                premium = min(30, 10 * (vacant_for[k] // 2)) if variant == "B" else 0
                gross = (d.base * (100 + premium) + 200) // 400
                if book.cash[fid] < pledged + 12 * gross:
                    stats["budget"] += 1
                    continue
                options = []
                for rid, p in people.items():
                    if (rid in interviewed or book.jobs.get(rid, ("outside",))[0] != "outside"
                            or cooling.get((rid, fid), 0) > week):
                        continue
                    quote = terms(p, d, gross, variant)
                    if isinstance(quote, str):
                        stats["screen_" + quote] += 1
                        continue
                    if book.cash[fid] < pledged + 12 * gross + quote.lessons * trainer_fee:
                        stats["screen_mentor"] += 1
                        continue
                    options.append((-fit(p, d), quote.travel, draw(seed, "rank", week, k, rid),
                                    rid, quote))
                if not options:
                    stats["no_candidate"] += 1
                    continue
                _, _, _, rid, contract = min(options)
                interviewed.add(rid)
                willing = 7400 if rid not in book.jobs else 4800
                willing += premium * 40 - int(contract.travel == 450)*700
                if draw(seed, "will", week, k, rid) >= willing:
                    cooling[rid, fid] = week + 4
                    stats["refused"] += 1
                    record(week, "refused", k, rid)
                    continue
                if rid in book.jobs:
                    book.end(week, rid, "outside")
                    stats["left_outside"] += 1
                require(rid not in book.jobs, "candidate already engaged")
                book.hire(week, rid, fid, gross)
                occupied[k] = contract
                pledged += 12*gross + contract.lessons*trainer_fee
                hired.add(rid)
                stats["hires"] += 1
                record(week, "accept", k, rid, gross, contract.lessons)

            book.move(week, fid, "costs", fixed, "fixed")
            supplied = 0
            delivered = []
            for k in slots:
                if k not in occupied:
                    vacant_for[k] += 1
                    stats["vacant"] += 1
                    continue
                vacant_for[k] = 0
                c = occupied[k]
                p = people[c.worker]
                learning = 360 if c.lessons else 0
                if learning:
                    book.move(week, fid, "training", trainer_fee, ("mentor", c.worker))
                    c.lessons -= 1
                    ever_trained.add(c.worker)
                    stats["trainee_minutes"] += learning
                    if not c.lessons:
                        stats["completed"] += 1
                book.pay(week, c.worker, fid, 2400-learning, learning, c.travel, c.limit)
                c.guarantee -= 1
                stats["filled"] += 1
                # A recurring issue: test batches at the line. Two already paid,
                # delivered weeks, with both operations; a title is not evidence.
                qualifies = (d.field == "engineering" and fit(p, d) >= 38
                             and p["skills"]["evidence"] >= 32)
                if new_trade and qualifies and not c.specialist and c.bottlenecks >= 2:
                    c.specialist = True
                    special.add(c.worker)
                    record(week, "quality_role", k, c.worker)
                capacity = 7 if learning else (12 if c.specialist else 10)
                units = min(capacity, demand - supplied)
                if units and not learning:
                    delivered.append(c)
                supplied += units
                record(week, "work", k, c.worker, units, learning)
            # Only a genuinely unserved queue after *all* colleagues worked counts.
            if demand > supplied:
                for c in delivered:
                    c.bottlenecks += 1
            # A paid trainer and downtime are costs even on an otherwise busy week.
            receipts = supplied * d.base * 45 // 1000
            book.move(week, "buyers", fid, receipts, "sales")
            book.move(week, fid, "costs", receipts // 5, "materials")
            stats["served"] += supplied
        stats["lost_weeks"] += len(ordinary - book.jobs.keys())
        for rid, (payer, _) in book.jobs.items():
            if payer == "outside":
                work = hours(people[rid])
                book.pay(week, rid, payer, work, 0, 150, work + 150)
            require((week, rid) in book.time, "active worker not paid")
        require(len(occupied) == sum(p != "outside" for p, _ in book.jobs.values()),
                "job count mismatch")
    net, minutes = book.audit()
    payroll = [e for e in book.journal if e[1] == "pay" and e[3] != "outside"]
    require(len(payroll) == stats["filled"], "payroll and shifts disagree")
    require(sum(row[7] for row in payroll) == stats["trainee_minutes"], "training minutes")
    require(stats["vacant"] + stats["filled"] == len(seats)*weeks, "lost seat")
    require(0 <= stats["served"] <= stats["demand"], "unearned sales")
    require(not (hired & {f["owner"] for f in x["firms"]}), "owner in candidate pool")
    return {**{k: stats[k] for k in (
        "vacant", "filled", "served", "demand", "hires", "left_outside", "refused",
        "insolvent", "separations", "trainee_minutes", "completed", "budget", "no_candidate",
        "screen_mentor", "screen_skills", "screen_hours", "screen_price", "screen_location")},
        "seats": len(seats), "desks": len(desks), "ordinary": len(ordinary),
        "lost": len(ordinary - book.jobs.keys()), "special": len(special),
        "trained": len(ever_trained), "net": net, "minutes": minutes,
        "exit_people": len(exits), "receipts": len(book.time), "lost_weeks": stats["lost_weeks"],
        "desk_net": sum(e[5] for e in payroll), "desk_minutes": sum(sum(e[6:9]) for e in payroll),
        "desk_gross": sum(e[4] for e in payroll), "mentoring": book.cash["training"],
        "desk_costs": book.cash["costs"], "sales": book.start["buyers"] - book.cash["buyers"],
        "transactions": len(book.journal)}

