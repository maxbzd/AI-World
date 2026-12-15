"""Eight-week synthetic experiment, isolated from the core and its wallet."""
from dataclasses import dataclass
from hashlib import sha256

from ledger import DAY, YEAR, family, i64, require, unique

ARMS = ("control", "archive", "parent", "outside", "grant")
EXPENSE = {"manual": 4200, "batch": 7000, "courier": 0, "decline": 0}
GRANT = 6000


def draw(n, *keys):
    """Counter-based draws: adding a visit does not move anyone's random stream."""
    return int.from_bytes(sha256(str(keys).encode()).digest()[:8], "big") % n


def adult(person, minute):
    return person["alive"] and minute - person["born"] >= 18 * YEAR


def check_transfer(wallet, source, target, amount):
    require(source != target and source in wallet and target in wallet, "invalid counterparties")
    require(i64(amount) and 0 < amount <= wallet[source], "unfunded or non-integer transfer")


class Journal:
    def __init__(self, initial):
        self.initial = dict(initial)
        self.wallet = dict(initial)
        self.events = []
        self.slots = set()

    def log(self, day, actor, kind, **data):
        eid = f"d{day}/{actor}/{kind}"
        self.events.append(dict(id=eid, day=day, actor=actor, kind=kind, **data))

    def spend(self, day, actor, slot):
        key = (day, actor, slot)
        require(key not in self.slots, "time spent twice")
        self.slots.add(key)

    def pay(self, actor, kind, source, target, amount):
        check_transfer(self.wallet, source, target, amount)
        self.wallet[source] -= amount
        self.wallet[target] += amount
        self.log(56, actor, kind, source=source, target=target, amount=amount)

    def verify(self):
        cash = dict(self.initial)
        seen = set()
        day = -1
        for row in self.events:
            require(row["day"] >= day, "motion backwards in journal")
            day = row["day"]
            require(row["id"] not in seen, "duplicate entry")
            seen.add(row["id"])
            if "amount" in row:
                check_transfer(cash, row["source"], row["target"], row["amount"])
                cash[row["source"]] -= row["amount"]
                cash[row["target"]] += row["amount"]
        require(cash == self.wallet and sum(cash.values()) == sum(self.initial.values()),
                "journal mismatch")


@dataclass(frozen=True)
class Offer:
    # Only visible facts. No access to the invoice, future query or hidden shelf table.
    cash: int
    known: int
    openness: int
    confidence: int
    outside: int
    reserve: int


def choose(offer):
    """One quote per path. Utility = forecast gross - materials + noncash fit."""
    chance = (offer.known * (offer.known - 1)) / 12
    if offer.confidence:
        chance = (3 * chance + 1) / 4
    scores = {"decline": offer.reserve}
    if offer.outside:
        scores["courier"] = offer.outside
    for method, price, fit in (
        ("manual", 8200, (100 - offer.openness) * 25),
        ("batch", 11900, offer.openness * 25),
    ):
        if offer.cash >= EXPENSE[method]:
            scores[method] = round(chance * price) - EXPENSE[method] + fit
    return max(scores, key=scores.get), scores


def packet(seed, i, stage):
    """A new order always has two distinct SKUs, not a replay of a lesson."""
    a = draw(4, seed, i, stage, "first")
    b = (a + 1 + draw(3, seed, i, stage, "second")) % 4
    return [a, b] if stage == "trial" else [b, a, b, a]


def execute(task, method, mapping):
    """Return the actual pick ticket. Batch picking consolidates shelf stops."""
    picks = [mapping[code] for code in task]
    if method == "batch":
        return [[shelf, picks.count(shelf)] for shelf in sorted(set(picks))]
    return picks


def check(task, method, answer, truth):
    # Independent verifier: expand the compact ticket back to individual items.
    required = [truth[code] for code in task]
    if not isinstance(answer, list):
        return False
    if method == "manual":
        return all(type(x) is int for x in answer) and answer == required
    if method == "batch":
        if not all(isinstance(pair, list) and len(pair) == 2
                   and all(type(x) is int for x in pair)
                   and 1 <= pair[1] <= len(task) for pair in answer):
            return False
        return (len(answer) == len(set(required))
                and [s for s, n in answer for _ in range(n)] == sorted(required))
    raise ValueError("unknown method")


def run(world, arm, *, prior_rate=35, match_mentor=False):
    require(0 <= prior_rate <= 100, "invalid prior")
    require(arm in ARMS, "unknown arm")
    require(not match_mentor or arm == "archive", "only archive can use matched access")
    at, seed = world["at"], world["seed"]
    graph = family(unique(world["events"], at))
    children = sorted(i for i, p in graph.items() if p["father"] == 1)
    funds = {i: world["after"]["people"][str(i)]["cash"] for i in children}
    log = Journal({**funds, "fund": 60_000, "buyer": 120_000, "supplier": 0})
    memory = {i: {} for i in children}
    access, learners, tested, passed = set(), set(), set(), set()

    def eligible(i, day):
        return adult(graph[i], at + day * DAY)

    # Common skill (a four-SKU shelf map); both sources can demonstrate it.
    # This is a laboratory endowment, independent of ownership or surname.
    truth = sorted(range(4), key=lambda k: (draw(2**32, seed, k, "shelf"), k))
    # Prior self-practice in the prepared state, never inferred from kinship.
    # Without this common background, continuation was impossible in control.
    prior = {}
    for i in children:
        if eligible(i, 0):
            for code in range(4):
                if draw(100, seed, i, code, "prior") < prior_rate:
                    memory[i][code] = truth[code]
            log.log(0, i, "prior", source="synthetic_pre_history", known=dict(memory[i]))
        prior[i] = frozenset(memory[i])
    teacher = {"archive": 2, "parent": 2, "grant": 2, "outside": 8}.get(arm)
    available = teacher is not None and eligible(teacher, 0)
    archive = arm == "archive"
    constrained = match_mentor or not archive
    if archive and available:
        for slot in range(4):
            log.spend(0, teacher, slot)
        log.log(0, teacher, "prepare", minutes=120)

    for week in range(4):
        day = 7 * (week + 1)
        adults = [i for i in children if eligible(i, day)]
        # Lottery among eligible locals, BEFORE anyone accepts. Fixed on (world, day, id).
        queue = sorted(adults, key=lambda i: (draw(2**32, seed, i, day, "slot"), i))
        capacity = 0
        for i in queue:
            if not available:
                reason = "no_source"
            elif teacher == 2 and graph[i]["mother"] != 2:
                reason = "no_parent_link"
            elif constrained and graph[i]["city"] != graph[teacher]["city"]:
                reason = "remote"
            elif constrained and capacity == 2:
                reason = "full"
            else:
                reason = "offered"
                access.add(i)
            p = graph[i]["traits"]
            accepts = draw(100, seed, i, day, "interest") < 50 + 50 * p["openness"]
            if reason != "offered" or not accepts:
                log.log(day, i, "no_lesson", source=teacher,
                        reason="declined" if reason == "offered" else reason)
                continue
            log.spend(day, i, 0)
            if not archive:
                log.spend(day, teacher, capacity)
            if constrained:
                capacity += 1
            learners.add(i)
            # Archive: one worked example. Tutor: one correction/retry on a miss.
            # Same unaided first attempt in both arms. No raw skill is copied.
            threshold = 45 + 45 * p["conscientiousness"]
            first = draw(100, seed, i, week, "recall") < threshold
            revised = not archive and not first and draw(100, seed, i, week, "retry") < threshold
            learned = first or revised
            if learned:
                memory[i][week] = truth[week]
            log.log(day, i, "lesson", source=teacher, archive=archive, code=week,
                    shelf=truth[week], first=first, retained=learned,
                    pupil_minutes=30, mentor_minutes=0 if archive else 30)
    if available:
        log.log(29, teacher, "source_removed", archive=archive)

    def try_picking(i, stage, method):
        # Source not available here. Unknown shelves are guesses, including in control.
        guesses = [memory[i].get(k, draw(4, seed, i, k, stage, "guess")) for k in range(4)]
        task = packet(seed, i, stage)
        answer = execute(task, method, guesses)
        ok = check(task, method, answer, truth)
        log.log(35 if stage == "trial" else 56, i, stage, method=method, task=task,
                answer=answer, ok=ok, learned_codes=sorted(memory[i]), minutes=30)
        return ok

    # Transfer probe, including untrained controls. Feedback is a bit, not an answer key.
    for i in children:
        if eligible(i, 35):
            log.spend(35, i, 0)
            tested.add(i)
            if try_picking(i, "trial", "manual"):
                passed.add(i)

    decisions = {}
    for i in children:
        if not eligible(i, 56):
            continue
        if i not in tested:
            log.log(56, i, "missed_trial", reason="under18_day35")
        if arm == "grant":
            log.pay(i, "grant", "fund", i, GRANT)
        outside = 0 if draw(5, seed, i, "vacancy") == 0 else 1600 + draw(2201, seed, i, "fee")
        offer = Offer(log.wallet[i], len(memory[i]), int(graph[i]["traits"]["openness"] * 100),
                      int(i in passed), outside, draw(4501, seed, i, "reserve"))
        choice, scores = choose(offer)
        log.log(56, i, "choice", scores=scores, method=choice, visible=vars(offer))
        cost = EXPENSE[choice]
        if cost:
            log.pay(i, "materials", i, "supplier", cost)
        ok = False
        if choice != "decline":
            log.spend(56, i, 0)
            if choice == "courier":
                # A separate, fixed-time local errand, not the family's shelf practice.
                log.log(56, i, "errand", minutes=30)
                ok = True
            else:
                ok = try_picking(i, "order", choice)
        payment = {"manual": 8200, "batch": 11900, "courier": outside, "decline": 0}[choice]
        if ok:
            log.pay(i, "payment", "buyer", i, payment)
        required = set(packet(seed, i, "trial")) if i in tested else set()
        traced = (i in passed and required <= memory[i].keys()
                  and bool(required - prior[i]))
        decisions[i] = dict(traced=traced, access=i in access, attended=i in learners, tested=i in tested,
                            passed=i in passed, choice=choice, accepted=ok,
                            net=(payment if ok else 0) - cost, final=log.wallet[i])
    log.verify()
    return dict(decisions=decisions, events=log.events, wallet={str(k): v for k, v in log.wallet.items()},
                dead=sum(not graph[i]["alive"] for i in children),
                minors=sum(graph[i]["alive"] and not eligible(i, 56) for i in children),
                minutes=len(log.slots) * 30)
