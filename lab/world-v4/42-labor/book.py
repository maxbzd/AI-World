"""One-week exclusivity and an integer ledger, independent of the hiring policy."""
from collections import Counter
from facts import require


class Book:
    def __init__(self, funds, net_bp):
        require(0 < net_bp <= 10000, "invalid net ratio")
        self.net_bp = net_bp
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
        require(origin != destination and type(amount) is int and 0 <= amount <= self.cash[origin],
                "invalid transfer")
        self.cash[origin] -= amount
        self.cash[destination] = self.cash.get(destination, 0) + amount
        self.journal.append((week, "move", origin, destination, amount, tag))
        self.done.add(key)

    def hire(self, week, worker, payer, gross):
        require(worker not in self.jobs and (week, worker) not in self.time, "double job")
        require(payer in self.start and type(gross) is int and gross > 0, "invalid job")
        self.jobs[worker] = (payer, gross)
        self.journal.append((week, "hire", worker, payer, gross))

    def end(self, week, worker, payer):
        require(worker in self.jobs and self.jobs[worker][0] == payer, "unmatched dismissal")
        del self.jobs[worker]
        self.journal.append((week, "end", worker, payer))

    def pay(self, week, worker, payer, work, learn, travel, limit):
        require(self.jobs.get(worker, (None,))[0] == payer, "inactive contract")
        require((week, worker) not in self.time, "duplicate shift")
        require(min(work, learn, travel) >= 0 and 0 < work + learn <= 2640
                and work + learn + travel <= limit, "hours")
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
                require((week, a, b, tag) not in seen and a != b and qty >= 0, "transfer replay")
                cash[a] -= qty
                cash[b] += qty
                seen.add((week, a, b, tag))
                require(cash[a] >= 0, "negative balance")
                continue
            worker, payer, *rest = data
            key = (week, worker)
            if event == "hire":
                require(worker not in active and key not in times and rest[0] > 0, "invalid hire")
                active[worker] = (payer, rest[0])
            elif event == "end":
                require(worker in active and active.pop(worker)[0] == payer, "invalid end")
            else:
                require(event == "pay" and key not in times, "invalid pay")
                gross, net, work, learn, travel, limit = rest
                require(active.get(worker) == (payer, gross), "wrong contract")
                require(net == (gross * self.net_bp + 5000) // 10000, "net mismatch")
                require(min(work, learn, travel) >= 0 and 0 < work + learn <= 2640
                        and work + learn + travel <= limit, "double time")
                times[key] = work + learn + travel
                cash[payer] -= gross
                cash["tax"] += gross - net
                cash[f"worker:{worker}"] += net
                require(cash[payer] >= 0, "negative payroll")
        require(dict(cash) == self.cash and sum(cash.values()) == sum(self.start.values()),
                "unreconciled balances")
        require(active == self.jobs and times == self.time, "unreconciled contracts")
        return sum(v for k, v in cash.items() if str(k).startswith("worker:")), sum(times.values())

