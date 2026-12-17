"""Offline #127 owner route. Runs only synthetic, freshly created saves (Linux)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time

DAY = 1440
FEE = 12345


def run(argv, data=None, *, enabled=False, reject=None, samples=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
    if enabled:
        env["AIWORLD_ARTISTS"] = "1"
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        start = time.monotonic()
        with subprocess.Popen(argv, stdin=subprocess.PIPE, env=env, stdout=stdout, stderr=stderr) as p:
            if data is not None:
                p.stdin.write(json.dumps(data, ensure_ascii=False).encode())
            p.stdin.close()
            _, status, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
            if samples is not None:
                samples.append((time.monotonic() - start, usage.ru_maxrss))
        stdout.seek(0)
        stderr.seek(0)
        text, error = stdout.read().decode(), stderr.read().decode()
        if reject:
            assert p.returncode == 2 and not text and json.loads(error)["reason"] == reject, (argv, error, text[:120])
            return
        assert p.returncode == 0, (argv, error)
        return json.loads(text) if enabled else text


def rows(path):
    db = sqlite3.connect(path)
    try:
        assert db.execute("pragma quick_check").fetchone() == ("ok",)
        return db.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
    finally:
        db.close()


def copy(src, dest):
    source = sqlite3.connect(src)
    target = sqlite3.connect(dest)
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()


def stats(path, after=0):
    events = rows(path)[after:]
    actions = [a for r in events if r[2] == "action_resolved"
               for a in json.loads(r[4])["actions"] if a["ok"]]
    sessions = [e["record"]["entry"] for a in actions for _, e in a["effects"]
                if e["type"] == "life" and e["record"]["change"] == "session"]
    private = [entry for entry in sessions if entry["activity"] not in ("work", "experience")]
    def count(kind):
        return sum(a["primitive"]["kind"] == kind for a in actions)
    return {"events": len(events), "artists": sum(r[2] == "artists_v1" for r in events),
            "ok_actions": len(actions), "meet": count("meet"), "works": count("create_work"),
            "life_sessions": len(sessions), "personal_sessions": len(private),
            "personal_minutes": sum(entry["minutes"] for entry in private),
            "work_monthly": sum(r[2] == "work_monthly" for r in events),
            "sqlite_bytes": path.stat().st_size}


def digest(path):
    # Copies have different file-bound world IDs; earlier headers also affect
    # the prefix token. All ordinary event payloads remain byte-for-byte intact.
    h = hashlib.sha256()
    for seq, at, kind, who, payload in rows(path):
        if kind == "artists_v1":
            obj = json.loads(payload)
            stamp = obj["record"]["request"]["stamp"]
            del stamp["world_id"], stamp["journal"]
            payload = obj
        h.update(json.dumps((seq, at, kind, who, payload), sort_keys=True).encode())
    return h.hexdigest()


def measurements(samples):
    return {"processes": len(samples), "ms": round(1000 * sum(s[0] for s in samples), 2),
            "peak_kib": max(s[1] for s in samples)}


class Player:
    def __init__(self, path, binary):
        self.path = path
        self.cmd = [binary, "--db", path, "--god"]
        self.samples = []
        self.trace = []
        self.times = []
        self.update()

    def call(self, *args, data=None, reject=None):
        return run(self.cmd + list(args), data, enabled=True, reject=reject, samples=self.samples)

    def update(self):
        self.state = self.call("inspect")
        self.stamp = self.state["stamp"]
        self.now = self.stamp["expected_minute"]
        self.people = {p["id"]: p for p in self.state["people"]}

    def advance(self, minute):
        self.call("advance", "--to", str(minute), data=self.stamp)
        self.times.append(minute)
        self.update()
        assert self.now == minute

    def act(self, actor, kind, *, deny=None, **params):
        request = {"actor": actor, "request_id": "take-%d" % self.stamp["expected_revision"],
                   "stamp": self.stamp, "action": {"kind": kind, **params}}
        preview = self.call("preview", data=request, reject=deny)
        receipt = self.call("apply", data=request, reject=deny)
        self.update()
        if deny:
            assert self.stamp == request["stamp"]
            self.trace.append([self.now, actor, kind, deny])
            return
        assert preview["effect"] == receipt["effect"] and receipt["accepted"]
        assert self.stamp["expected_revision"] == receipt["seq"] == request["stamp"]["expected_revision"] + 1
        self.trace.append([self.now, actor, kind, receipt["seq"]])
        if kind in ("record", "release"):
            snapshot = self.state
            echo = self.call("apply", data=request)
            self.update()
            assert snapshot == self.state and echo["seq"] == receipt["seq"]
            assert echo["cost_minutes"] == 0 and echo["new_transfers"] == [] and echo["status"] == "replayed"
        return receipt

    def pair(self, a, b):
        self.act(a, "invite", studio=self.studio, member=b)
        self.act(b, "join", studio=self.studio)

    def plan(self, a, b, slot, patron=None):
        bps = 5000 if patron else 0
        cast = [{"member": a, "bps": bps, "roles": ["author", "organizer"]},
                {"member": b, "bps": bps, "roles": ["director", "editor", "performer"]}]
        terms = {"title": "Площадь" if patron else "Параллель", "studio": self.studio, "slot": slot,
                 "deadline": slot + 60, "fee_minor": FEE if patron else 0, "patron": patron, "cast": cast}
        return self.act(a, "plan", deal=terms)["seq"]

    def sign(self, a, b, project, after_exit=True):
        self.act(a, "sign", project=project, after_exit=True,
                 parts=[{"role": "author", "notes": [0, 2, 5, 1, 7, 2, 3, 6]},
                        {"role": "organizer", "repeats": 2}])
        self.act(b, "sign", project=project, after_exit=after_exit,
                 parts=[{"role": "director", "bpm": 98}, {"role": "editor", "rotate": 1},
                        {"role": "performer", "accents": [8, 1, 3, 1, 8, 2, 5, b % 9 + 1]}])


def case(path, binary, *, restricted=False):
    player = Player(path, binary)
    start = player.now
    result = {"world_id": player.stamp["world_id"], "seed": player.stamp["seed"],
              "releases": [], "trace": player.trace, "checkpoints": player.times}
    def finish(reason=None):
        if reason:
            result["stop"] = reason
        player.advance(start + 7 * DAY)
        return result, player.samples
    slot = start + 20 * 60
    player.advance(slot - 1)
    ready = [i for i, p in player.people.items() if p["can_record"]]
    employed = [i for i in ready if player.people[i]["employed"]]
    if len(ready) < 2 or not employed:
        return finish("no first pair")
    a = employed[0]
    b = next(i for i in ready if i != a)
    other = [i for i in player.people if i not in (a, b)]
    patrons = [i for i in other if player.people[i]["cash_minor"] >= FEE]
    if len(other) < 2 or not patrons:
        return finish("no patron or replacement")
    buyer = patrons[-1]
    c = next(i for i in other if i != buyer)
    player.studio = player.act(a, "found", title="После смены")["seq"]
    player.pair(a, b)
    first = player.plan(a, b, slot, buyer)
    player.sign(a, b, first, not restricted)
    missed = player.plan(a, b, slot)
    player.advance(slot)
    if not all(player.people.get(i, {}).get("can_record") for i in (a, b)):
        return finish("busy at first take")
    player.act(a, "record", project=missed, deny="MissingConsent")
    recording = player.act(a, "record", project=first)
    assert recording["cost_minutes"] == 90 and not player.state["catalog"]
    player.advance(slot + 45)
    assert player.state["phases"][str(missed)] == "missed"
    player.act(a, "record", project=missed, deny="NotSession")
    player.act(b, "cancel", project=missed)
    player.act(b, "leave", studio=player.studio)
    player.pair(a, c)
    ids = [buyer, a, b, c]
    def wallets():
        return {i: player.people[i]["cash_minor"] for i in ids}
    before = wallets()
    player.act(a, "release", project=first, deny="WrongBuyer")
    paid = player.act(buyer, "release", project=first, deny="GrantExpired" if restricted else None)
    if restricted:
        assert wallets() == before and not player.state["catalog"]
        return finish("GrantExpired")
    after = wallets()
    player.act(buyer, "release", project=first, deny="Closed")
    assert after == wallets()
    delta = {i: after[i] - before[i] for i in ids}
    assert delta == {buyer: -FEE, min(a,b): 6173, max(a,b): 6172, c: 0}
    assert len(paid["new_transfers"]) == 3 and sum(delta.values()) == 0
    result.update({"buyer": buyer, "first_cast": [a, b], "second_cast": [a, c],
                   "before": before, "after": after, "minutes": 90,
                   "policies": {"A": {a: (FEE + 1) // 2, c: (FEE + 1) // 2},
                                "B": {a: FEE // 2, b: FEE // 2},
                                "C": {i: delta[i] for i in [a, b]}}})
    result["releases"].append(paid["seq"])
    for day in range(1, 7):
        later = slot + day * DAY
        player.advance(later - 1)
        if not all(player.people.get(i, {}).get("can_record") for i in (a, c)):
            continue
        second = player.plan(a, c, later)
        player.sign(a, c, second)
        player.advance(later)
        if not all(player.people.get(i, {}).get("can_record") for i in (a, c)):
            player.act(a, "cancel", project=second)
            continue
        player.act(a, "record", project=second)
        player.advance(later + 45)
        before = wallets()
        free = player.act(a, "release", project=second)
        assert not free["new_transfers"] and before == wallets()
        result["releases"].append(free["seq"])
        result["minutes"] += 90
        break
    if len(result["releases"]) != 2:
        result["stop"] = "no second common evening"
    player.advance(start + 7 * DAY)
    releases = run(player.cmd[:-1] + ["catalog"], enabled=True)["releases"]
    assert releases == player.state["catalog"] and len(releases) == len(result["releases"])
    for release, pair in zip(releases, ([a, b], [a, c])):
        assert [credit["member"] for credit in release["credits"]] == pair
        assert not any(k in json.dumps(release) for k in ("bps", "cash", "patron", "fee_minor"))
    result["catalog"] = releases
    return result, player.samples


def corruption_checks(root, binary, paid):
    # Never touch the source. These are copies of the actual paid path;
    # no edited database is reused as a candidate for any other test.
    changes = {
        "duplicate_amount": ("update events set payload=json_set(payload,'$.record.effect.transfers[1].amount_minor',99999) where seq=?", (paid,)),
        "duplicate_receiver": ("update events set payload=json_set(payload,'$.record.effect.transfers[1].member',json_extract(payload,'$.record.effect.transfers[2].member')) where seq=?", (paid,)),
        "wrong_revision": ("update events set payload=json_set(payload,'$.record.request.stamp.expected_revision',1) where seq=?", (paid,)),
        "wrong_version": ("update events set payload=json_set(payload,'$.record.payload_version',2) where seq=?", (paid,)),
        "wrong_prefix": ("update events set payload=json_set(payload,'$.record.request.stamp.journal','ffffffffffffffff') where seq=?", (paid,)),
        "wrong_kind": ("update events set kind='born' where seq=?", (paid,)),
        "wrong_actor_index": ("update events set subject=1 where seq=?", (paid,)),
        "gap": ("delete from events where seq=?", (paid,)),
        "truncated": ("delete from events where seq=(select max(seq) from events)", ()),
        "pending": ("insert or replace into meta(key,value) values ('studio','pending')", ()),
    }
    for label, (sql, args) in changes.items():
        path = root / ("broken-" + label + ".db")
        copy(root / "on.db", path)
        db = sqlite3.connect(path)
        try:
            assert db.execute(sql, args).rowcount == 1
            db.commit()
        finally:
            db.close()
        before = rows(path)
        response = subprocess.run([binary, "--db", path, "catalog"], capture_output=True,
                                  env={**os.environ, "AIWORLD_ARTISTS": "1"})
        assert response.returncode == 2 and not response.stdout, label
        assert json.loads(response.stderr)["accepted"] is False and rows(path) == before, label
    return list(changes)


def test(args, seed, root):
    stock, current, binary = args.stock, args.bin_dir / "aiworld", args.bin_dir / "aiworld-artists"
    old = root / "old.db"
    run([stock, "new", "--db", old, "--seed", str(seed), "--residents", "16"])
    def week(exe, path, samples=None):
        run([exe, "run", "--db", path, "--days", "7", "--mind", "mock", "--parallel", "0"], samples=samples)
    week(stock, old)
    initial = rows(old)
    result = {"seed": seed, "initial": stats(old)}
    run([binary, "--db", old, "--god", "inspect"], reject="ArtistsOff")
    run([binary, "--db", old, "inspect"], enabled=True, reject="OwnerConfirmationRequired")
    assert rows(old) == initial
    for name, exe in (("base", stock), ("aa", stock), ("off", current)):
        target = root / (name + ".db")
        copy(old, target)
        samples = []
        week(exe, target, samples)
        result[name] = {**stats(target, len(initial)), **measurements(samples), "sha": digest(target)}
        if name == "base":
            control = rows(target)
        else:
            assert control == rows(target)
    for name in ("on", "repeat", "restricted"):
        target = root / (name + ".db")
        copy(old, target)
        evidence, samples = case(target, binary, restricted=name == "restricted")
        result[name] = {**stats(target, len(initial)), **measurements(samples), "sha": digest(target),
                        "stop": evidence.get("stop"), "releases": evidence["releases"]}
        if name == "on":
            result["route"] = evidence
        if name == "repeat":
            assert result["on"]["sha"] == result[name]["sha"]
        if name == "restricted" and result["on"]["releases"]:
            assert result[name]["stop"] == "GrantExpired" and not result[name]["releases"]
    # Match the stop/close boundaries of the owner, without any artistic actions.
    target = root / "passive.db"
    copy(old, target)
    passive = Player(target, binary)
    for at in result["route"]["checkpoints"]:
        passive.advance(at)
    result["passive"] = {**stats(target, len(initial)), **measurements(passive.samples), "sha": digest(target)}
    assert rows(target) == control
    # Day 14 midnight is the paired whole-week endpoint. Continue through
    # 20:45 in all matched arms: exactly seven days after paid release.
    for label in ("passive", "on", "repeat", "restricted"):
        path = root / (label + ".db")
        check = Player(path, binary)
        check.advance(check.now + 20 * 60 + 45)
        assert len(check.state["catalog"]) == len(result[label].get("releases", []))
        result[label]["after_7d"] = digest(path)
    assert result["on"]["after_7d"] == result["repeat"]["after_7d"]
    if result["on"]["releases"]:
        result["rejected"] = corruption_checks(root, binary, result["on"]["releases"][0])
    assert rows(old) == initial
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stock", type=Path, required=True)
    ap.add_argument("--bin-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("seeds", nargs="+", type=int)
    opts = ap.parse_args()
    if not __debug__:
        ap.error("run without -O")
    with opts.out.open("x") as output:
        for number in opts.seeds:
            with tempfile.TemporaryDirectory(prefix="artists-127-") as tmp:
                row = test(opts, number, Path(tmp))
                print(json.dumps(row, ensure_ascii=False), file=output, flush=True)
                print(number, row["on"]["releases"], row["on"]["stop"], row["restricted"]["stop"], flush=True)
