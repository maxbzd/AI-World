"""One-week exclusivity and an integer ledger, independent of the hiring policy."""
from collections import Counter
from facts import require


def calendar(payer, work, learn, travel, limit):
    if not all(type(n) is int for n in (work, learn, travel, limit)):
        return False
    if payer == "outside":
        return work in (1200, 2310, 2400) and learn == 0 and travel == 150 and limit == work + travel
    return (learn in (0, 360) and work + learn == 2400 and travel in (150, 450)
            and limit in (2700, 3000) and work + learn + travel <= limit)


def route(a, b, tag, start):
    if tag == "sales":
        return a == "buyers" and type(b) is int and b in start
    if type(a) is not int or a not in start:
        return False
    return ((tag in ("fixed", "materials") and b == "costs") or
            (isinstance(tag, tuple) and len(tag) == 2 and tag[0] == "mentor"
             and type(tag[1]) is int and b == "training"))


class Book:
    def __init__(self, funds, net_bp):
        require(0 < net_bp <= 10000, "invalid net ratio")
        self.net_bp = net_bp
        require(all(type(f) is int for f in funds), "firm ids")
        self.cash = dict(funds)
        # Explicit boundaries of a closed experiment, not money in the game.
        self.cash.update({"buyers": 10**15, "outside": 10**15,
                          "training": 0, "tax": 0, "costs": 0})
        require(all(type(v) is int and v >= 0 for v in self.cash.values()), "opening funds")
        self.start = self.cash.copy()
        self.jobs = {}
        self.time = {}
        self.journal = []
        self.done = set()

    def move(self, week, origin, destination, amount, tag):
        key = (week, origin, destination, tag)
        require(key not in self.done, "duplicate entry")
        require(route(origin, destination, tag, self.start) and type(amount) is int
                and 0 <= amount <= self.cash[origin],
                "invalid transfer")
        self.cash[origin] -= amount
        self.cash[destination] = self.cash.get(destination, 0) + amount
        self.journal.append((week, "move", origin, destination, amount, tag))
        self.done.add(key)

    def hire(self, week, worker, payer, gross):
        require(worker not in self.jobs and (week, worker) not in self.time, "double job")
        require((payer == "outside" or type(payer) is int and payer in self.start)
                and type(gross) is int and gross > 0, "invalid job")
        self.jobs[worker] = (payer, gross)
        self.journal.append((week, "hire", worker, payer, gross))

    def end(self, week, worker, payer):
        require(worker in self.jobs and self.jobs[worker][0] == payer, "unmatched dismissal")
        del self.jobs[worker]
        self.journal.append((week, "end", worker, payer))

    def pay(self, week, worker, payer, work, learn, travel, limit):
        require(self.jobs.get(worker, (None,))[0] == payer, "inactive contract")
        require((week, worker) not in self.time, "duplicate shift")
        require(calendar(payer, work, learn, travel, limit), "hours")
        gross = self.jobs[worker][1]
        require(self.cash[payer] >= gross, "unfunded payroll")
        net = (gross * self.net_bp + 5000) // 10000
        self.time[week, worker] = work + learn + travel
        # One immutable receipt includes withholding and occupied minutes.
        self.cash[payer] -= gross
        account = f"worker:{worker}"
        self.cash[account] = self.cash.get(account, 0) + net
        self.cash["tax"] += gross - net
        self.journal.append((week, "pay", worker, payer, gross, net, work, learn, travel, limit))

    def audit(self):
        """Reconstruct balances and temporal contracts, without trusting cached totals."""
        cash = Counter(self.start)
        active = {}
        times = {}
        seen = set()
        last = -1
        for week, event, *data in self.journal:
            require(week >= last, "record order")
            last = week
            if event == "move":
                a, b, qty, tag = data
                require((week, a, b, tag) not in seen and route(a, b, tag, self.start)
                        and type(qty) is int and qty >= 0, "transfer replay")
                cash[a] -= qty
                cash[b] += qty
                seen.add((week, a, b, tag))
                require(cash[a] >= 0, "negative balance")
                continue
            worker, payer, *rest = data
            key = (week, worker)
            if event == "hire":
                require(worker not in active and key not in times and rest[0] > 0
                        and (payer == "outside" or type(payer) is int and payer in self.start),
                        "invalid hire")
                active[worker] = (payer, rest[0])
            elif event == "end":
                require(worker in active and active.pop(worker)[0] == payer, "invalid end")
            else:
                require(event == "pay" and key not in times, "invalid pay")
                gross, net, work, learn, travel, limit = rest
                require(active.get(worker) == (payer, gross), "wrong contract")
                require(net == (gross * self.net_bp + 5000) // 10000, "net mismatch")
                require(calendar(payer, work, learn, travel, limit), "double time")
                times[key] = work + learn + travel
                cash[payer] -= gross
                cash["tax"] += gross - net
                cash[f"worker:{worker}"] += net
                require(cash[payer] >= 0, "negative payroll")
        require(dict(cash) == self.cash and sum(cash.values()) == sum(self.start.values()),
                "unreconciled balances")
        require(active == self.jobs and times == self.time and seen == self.done,
                "unreconciled contracts")
        return sum(v for k, v in cash.items() if str(k).startswith("worker:")), sum(times.values())

