"""Exercise actual executables on temporary copies. Linux, Python 3.11+, no network."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from time import perf_counter_ns

p = argparse.ArgumentParser()
p.add_argument("--base", type=Path, required=True, help="stock 5f3e190 aiworld executable")
p.add_argument("--bin", type=Path, default=Path(os.getenv("CARGO_TARGET_DIR", "target")) / "debug")
p.add_argument("--holdout", action="store_true")
p.add_argument("--output", type=Path, required=True)
args = p.parse_args()
BASE = args.base.resolve()
CORE = args.bin.resolve() / "aiworld"
ORDERS = args.bin.resolve() / "aiworld-freelance"
CLOCK = args.bin.resolve() / "examples" / "freelance_clock"
START, DAY, END, PRICE = 1200, 1440, 7 * 1440, 12345
CLEAN = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}


def call(exe, *argv, body=None, enabled=False, expect=0):
    """wait4 gives a per-child high water mark, not the parent's cumulative maximum."""
    env = dict(CLEAN)
    if enabled:
        env["AIWORLD_FREELANCE"] = "1"
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as out:
        if body is not None:
            source.write(json.dumps(body).encode())
            source.seek(0)
        start = perf_counter_ns()
        with subprocess.Popen([exe, *map(str, argv)], env=env, stdin=source,
                              stdout=out, stderr=subprocess.STDOUT) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
        elapsed = (perf_counter_ns() - start) // 1000
        out.seek(0)
        raw = out.read().decode()
        if proc.returncode != expect:
            raise RuntimeError((exe.name, argv, body, raw))
        return raw, elapsed, usage.ru_maxrss


def rows(path, normalize=False):
    db = sqlite3.connect(path)
    try:
        data = db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
    finally:
        db.close()
    if normalize:
        for i, (seq, t, kind, who, raw) in enumerate(data):
            if kind == "freelance_v1":
                receipt = json.loads(raw)["record"]
                # The file binding, recursive journal hash, and seal differ across copies.
                del receipt["command"]["world_id"], receipt["command"]["expected_state"], receipt["seal"]
                data[i] = (seq, t, kind, who, json.dumps(receipt, sort_keys=True))
    return data


def stats(data):
    actions = [act for *_, raw in data for act in json.loads(raw).get("actions", [])]
    effects = [pair[1] for container in [json.loads(x[-1]) for x in data] + actions
               for pair in container.get("effects", [])]
    sessions = [e["record"]["entry"] for e in effects if e["type"] == "life"
                and e["record"]["change"] == "session"]
    # life::Change::Session also stores work experience, which does not
    # consume the optional daily slot. Keep both figures.
    optional = [e for e in sessions if e["activity"] not in ("work","experience")]
    return dict(optional=len(optional), optional_min=sum(e["minutes"] for e in optional),
                events=len(data), orders=sum(r[2] == "freelance_v1" for r in data),
                actions=len(actions), meetings=sum(a["ok"] and a["primitive"]["kind"] == "meet"
                                                   for a in actions),
                sessions=len(sessions), session_min=sum(e["minutes"] for e in sessions))


def backup(source, dest):
    a, b = sqlite3.connect(source), sqlite3.connect(dest)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


class Route:
    def __init__(self, path):
        self.path = path
        self.rejected, self.trace, self.clock, self.ops = [], [], [], []
        self.peak = self.counter = 0

    def rpc(self, exe, *argv, **opts):
        raw, usec, peak = call(exe, *argv, **opts)
        self.peak = max(self.peak, peak)
        if exe == CLOCK:
            self.clock.append([argv[-1], usec])
        else:
            self.ops.append(usec)
        return json.loads(raw)

    def advance(self, t):
        return self.rpc(CLOCK, self.path, t)

    def view(self, actor):
        return self.rpc(ORDERS, "--db", self.path, "--actor", actor)

    def act(self, actor, op, *, reject=None, retry=False, **args):
        v = self.view(actor)
        self.counter += 1
        req = dict(actor=actor, world_id=v["world_id"], expected_minute=v["now_minute"],
                   expected_revision=v["revision"], expected_state=v["state"],
                   request_id=f"q-{self.counter}", action=dict(op=op, **args))
        cli = (ORDERS, "--db", self.path, "--actor", actor, "--god")
        if self.counter == 1:
            assert self.rpc(*cli, body=req, expect=1)["reason"] == "disabled"
        out = self.rpc(*cli, body=req, enabled=True, expect=1 if reject else 0)
        if reject:
            assert not out["accepted"] and out["reason"] == reject, out
            assert v == self.view(actor)
            self.rejected.append([actor, op, reject])
            return
        assert out["accepted"] and out["reason"] == "recorded"
        seq = out["revision"]
        assert seq == v["revision"] + 1 and out["event_refs"] == [seq]
        if retry:
            repeat = self.rpc(*cli, body=req, enabled=True)
            assert repeat["event_refs"] == [seq] and repeat["reason"] == "already_recorded"
            assert repeat["transfer"] is None and repeat["cost_minutes"] == 0
        self.trace.append(dict(seq=seq, at=v["now_minute"], actor=actor, action=req["action"],
                               transfer=out["transfer"], cost=out["cost_minutes"], retry=retry))
        return seq

    def balances(self, people):
        return [self.view(i)["cash_minor"] for i in people]

    def money(self, actor, op, order, people, gross, fee, **opts):
        before = self.balances(people)
        self.act(actor, op, order=order, retry=True, **opts)
        after = self.balances(people)
        delta = [a-b for a,b in zip(after, before)]
        assert delta == [-gross, gross-fee, fee], delta
        self.trace[-1].update(before=before, after=after)


def scenario(db, seed):
    x = Route(db)
    x.advance(START)
    ready = []
    for i in range(1, 17):
        v = x.view(i)
        if v["free_now"] and v["cash_minor"] >= 2 * PRICE:
            ready.append((v["skill"], i))
    ready.sort()
    data = {"ready": ready, "busy_days": [], "rejections": x.rejected, "trace": x.trace}
    if len(ready) < 4:
        data["status"] = "too_few_candidates"
    else:
        # Pair by adjacent skill, then ID. No filtering by outcome.
        _, u, v = min((b[0]-a[0], a, b) for a,b in zip(ready, ready[1:]))
        a, b = u[1], v[1]
        buyer, service = [i for _, i in ready if i not in (a,b)][:2]
        base = 200 + (seed % 11) * 4
        total = base * 5
        equal = [total//4] * 4
        double = [base*2, base, base, base]

        def scope(split, skill=0):
            return dict(brief=dict(reserve_uah=total, split=split, min_skill=skill),
                        price_minor=PRICE, days=10, service=service)

        act = x.act
        refused = act(buyer, "open", terms=scope("equal", u[0]+1))
        act(a, "offer", order=refused, price_minor=PRICE, reject="skill")
        act(buyer, "cancel", order=refused)
        one = act(buyer, "open", terms=scope("double_first"))
        for who in [a,b]:
            act(who, "offer", order=one, price_minor=PRICE)
        bids = x.view(buyer)["orders"][0]["candidates"]
        assert len(bids) == 2
        data["first_rank"] = bids
        act(buyer, "select", order=one, worker=a)
        package = act(b, "list", terms=scope("equal"))
        two = act(buyer, "hire", package=package)
        act(b, "unlist", package=package)
        for who, order, weights in [(a, one, [2,1,1,1]), (b, two, [1]*4)]:
            act(who, "outline", order=order, weights=weights, retry=True)
        x.advance(START+30)
        deposits = {one: (seed % 2)*3086, two: (1-seed % 2)*3086}
        for who, order in [(a, one), (b, two)]:
            x.money(buyer, "approve", order, [buyer,who,service], deposits[order], 0,
                    advance=bool(deposits[order]))
            act(who, "submit", order=order, for_order=order, weekly_uah=equal, reject="busy")

        state = "waiting"
        for day in range(1, 7):
            now = START + DAY*day
            x.advance(now)
            if state == "waiting":
                if not all(x.view(i)["free_for_submission"] for i in (a,b)):
                    data["busy_days"].append(day)
                    continue
                for who, order, wrong_ref, values in [(a,one,two,equal),(b,two,one,double)]:
                    act(who, "submit", order=order, for_order=wrong_ref, weekly_uah=values,
                        reject="wrong_document")
                    act(who, "submit", order=order, for_order=order, weekly_uah=values)
                x.advance(now+45)
                for order in [one,two]:
                    act(buyer, "accept", order=order, reject="requirements")
                act(buyer, "revise", order=one)
                act(b, "dispute", order=two)
                x.money(buyer, "resolve", two, [buyer,b,service], PRICE//2-deposits[two],172)
                act(buyer, "review", order=two, stars=1)
                state = "correction"
            elif state == "correction":
                if not x.view(a)["free_now"]:
                    data["busy_days"].append(day)
                    continue
                act(a, "submit", order=one, for_order=one, weekly_uah=double)
                x.advance(now+30)
                x.money(buyer, "accept", one, [buyer,a,service], PRICE-deposits[one],345)
                act(buyer, "review", order=one, stars=5)
                state = "paid"
            elif state == "paid" and all(x.view(i)["free_now"] for i in (a,b)):
                order = act(buyer,"open",terms=scope("equal"))
                for who in [a,b]:
                    act(who,"offer",order=order,price_minor=PRICE)
                data["return_rank"] = x.view(buyer)["orders"][0]["candidates"]
                act(buyer,"cancel",order=order)
                state = "returned"
        data.update(status=state, ids=[buyer,a,b,service])

    final = x.advance(END)
    raw = rows(db)
    assert raw == rows(db)
    actual = [(seq,json.loads(r)["record"]) for seq,_,k,_,r in raw if k=="freelance_v1"]
    assert len(actual) == len(x.trace)
    for (seq,e), item in zip(actual,x.trace):
        assert [seq,e["command"]["action"],e["transfer"],e["cost_minutes"]] == [
            item["seq"],item["action"],item["transfer"],item["cost"]]
    totals = stats(raw)
    totals.update(work_min=sum(i["cost"] for i in x.trace), receipts=len(actual),
                  work=final["work"], digest=final["digest"])
    data["observed"] = totals
    return data, x


def trial(seed, root):
    orig = root / "fresh.db"
    call(BASE, "new", "--db", orig, "--residents", 16, "--seed", seed)
    report = {"seed":seed}
    for mode, exe in [("base",BASE),("off",CORE),("off_repeat",CORE)]:
        copy = root / f"{mode}.db"
        backup(orig,copy)
        _, us, rss = call(exe,"run","--db",copy,"--days",7)
        data = rows(copy)
        if mode=="base":
            baseline = data
        else:
            assert baseline == data, (seed, mode)
        report[mode] = dict(stats(data), wall_us=us, rss_kib=rss)
    for mode in ("changed","changed_repeat"):
        copy = root / f"{mode}.db"
        backup(orig,copy)
        result, route = scenario(copy,seed)
        normalized = rows(copy,True)
        if mode=="changed":
            first = normalized
            report["case"] = result
            checkpoints = [t for t,_ in route.clock]
        else:
            assert normalized == first and result == report["case"], seed
        report[mode] = dict(clock_us=sum(u for _,u in route.clock),owner_us=sum(route.ops),
                            calls=len(route.ops),peak_kib=route.peak)
    shadow = root / "shadow.db"
    backup(orig,shadow)
    s=Route(shadow)
    for t in checkpoints:
        s.advance(t)
    report["shadow"]=dict(stats(rows(shadow)),clock_us=sum(u for _,u in s.clock),peak_kib=s.peak)
    report["normalized_sha256"]=hashlib.sha256(json.dumps(first).encode()).hexdigest()
    report["off_shadow_equal"] = rows(shadow) == baseline
    return report


if __name__ == "__main__":
    seeds = range(133011,133019) if args.holdout else [133001,133002]
    reports = []
    for seed in seeds:
        with tempfile.TemporaryDirectory(prefix="orders133-") as tmp:
            entry=trial(seed,Path(tmp))
            reports.append(entry)
            print(seed,entry["case"]["status"],entry["case"]["observed"],flush=True)
        args.output.write_text(json.dumps(reports,ensure_ascii=False,indent=2)+"\n")
