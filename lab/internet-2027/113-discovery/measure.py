"""Linux: compare both rankings with fresh generated MockMind worlds. No HTTP."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
from collections import defaultdict

WEEK = 10080


def require(flag, msg):
    if not flag:
        raise ValueError(msg)


def run(cmd, mode="OFF", expect=True):
    env = dict(os.environ, AIWORLD_SOCIAL=mode)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.monotonic_ns()
        p = subprocess.Popen(cmd, stdout=out, stderr=err, env=env)
        # wait4.ru_maxrss can include the parent Python reporter before
        # exec. Sample the actual binary's Linux high-water mark instead.
        high_water = 0
        while True:
            done, status, _ = os.wait4(p.pid, os.WNOHANG)
            if done:
                break
            try:
                with open(f"/proc/{p.pid}/status") as f:
                    for line in f:
                        if line.startswith("VmHWM:"):
                            high_water = max(high_water, int(line.split()[1]))
                            break
            except (FileNotFoundError, ProcessLookupError):
                pass
            time.sleep(0.01)
        elapsed = round((time.monotonic_ns() - start) / 1e6, 1)
        p.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        err.seek(0)
        require((p.returncode == 0) == expect, [cmd, err.read().decode()[:500]])
        return out.read(), elapsed, high_water


def digest(db):
    sha = hashlib.sha256()
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        for row in c.execute("select seq,t,kind,subject,payload from events order by seq"):
            sha.update(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode())
            sha.update(b"\n")
        sha.update(c.execute("select value from meta where key='now'").fetchone()[0].encode())
    return sha.hexdigest()


def inspect(db, raw):
    # Match reads only by public post ID and observations before the display.
    # An event at minute t+a may precede another reader's reflection at t.
    posts, follows, proofs, marks = {}, {}, {}, {}
    followers = defaultdict(set)
    meetings = 0
    events = 0
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        for seq, t, kind, actor, data in c.execute(
                "select seq,t,kind,subject,payload from events order by seq"):
            events += 1
            require(seq == events, "event hole")
            if kind == "reflected":
                marks[actor, t] = seq
            if kind != "action_resolved":
                continue
            event = json.loads(data)
            require(actor == event["id"], "wrong actor")
            for a in event["actions"]:
                prim = a["primitive"]
                if prim["kind"] == "meet" and a["ok"]:
                    meetings += any(k == prim["who"] and d["type"] == "remember"
                                    for k, d in a["effects"])
                for who, delta in a["effects"]:
                    if delta["type"] == "post":
                        require(a["ok"] and actor == who and delta["id"] not in posts, "post")
                        posts[delta["id"]] = (actor, seq, t)
                    if delta["type"] == "follow":
                        author = delta["target"]
                        require(a["ok"] and actor == who and actor != author, "follow")
                        require((actor, author) not in follows, "duplicate follow")
                        follows[actor, author] = seq
                        followers[author].add(seq)
                src = a.get("follow_origin")
                if not src:
                    continue
                author, post = src["author"], src["post"]
                pub_author, pub_seq, published = posts[post]
                key = actor, src["week"]
                require(key not in proofs and pub_author == author and published == src["published"]
                        and follows.get((actor, author)) == seq
                        and a["effects"] == [[actor, {"type": "follow", "target": author}]]
                        and a["minutes"] == 2 and a["price"] is None and a["ok"]
                        and prim == {"kind": "follow", "who": author} and actor == src["reader"]
                        and pub_seq < seq and published <= src["week"] < t, "false proof")
                proofs[key] = dict(reader=actor, author=author, post=post, source_seq=pub_seq,
                                   follow_seq=seq, published=published, at=t, week=src["week"])

    hits, readers, small, later = set(), set(), set(), set()
    slots = displays = refused = read_new = minutes = requested = 0
    history = defaultdict(list)
    for line in raw.splitlines():
        obs = json.loads(line)
        r, t = obs["reader"], obs["week"]
        key = r, t
        proof = proofs.get(key)
        seq = marks[key]
        rec, read = obs["recommendation"], obs["read"]
        require(obs["minutes"] >= 0 and obs["minutes"] + (2 if proof else 0) <= 8, "budget")
        require(len(obs["following"]) <= 4, "overbooked")
        requested += obs["requested"]
        require(not proof or obs["requested"], "action without intent")
        minutes += obs["minutes"] + (2 if proof else 0)
        if read:
            require(obs["opened"] and (read in obs["following"] or read == rec), "not offered")
            author, pub, when = posts[read]
            require(t-WEEK < when <= t and pub < seq, "future read")
            history[r, author].append((t, read))
        if not rec:
            continue
        slots += 1
        author, pub, when = posts[rec]
        require(when <= t and when > t-WEEK and pub < seq
                and follows.get((r, author), seq) >= seq, "not new")
        if obs["opened"]:
            displays += 1
            hits.add(author)
            if not any(s < seq for s in followers[author]):
                small.add(author)
            if rec == read:
                read_new += 1
                readers.add((r, author))
            else:
                refused += 1
        if proof:
            require(rec == read == proof["post"] and obs["start"] + obs["minutes"] == proof["at"],
                    "source doesn't match read")
    for p in proofs.values():
        for when, post in history[p["reader"], p["author"]]:
            if when - p["week"] >= WEEK and post != p["post"]:
                p.update(return_week=when, return_post=post, return_seq=posts[post][1])
                later.add((p["reader"], p["author"]))
                break
    require(not raw or slots and refused and proofs, "no opportunities, refusal or attribution")
    trace = next((p for p in proofs.values() if "return_post" in p), next(iter(proofs.values()), None))
    return dict(events=events, posts=len(posts), meetings=meetings, slots=slots, displayed=displays,
                authors=len(hits), small=len(small), unread=refused, read_new=read_new,
                read_pairs=len(readers), requested=requested, followed=len(proofs), later=len(later),
                minutes=minutes, follow_minor=0, trace=trace)


def one(tmp, args, seed, mode, suffix="", stock=False):
    db = tmp/f"{mode}{suffix}.db"
    cmd = [args.stock if stock else args.main, db, str(seed), "48", "42"]
    if suffix == "split":
        cmd += ["split"]
    raw, ms, rss = run(cmd, mode)
    require(bool(raw) == (mode in ("A", "B", "D", "E")), "unexpected observer output")
    require(rss > 0, "missing child memory sample")
    before = digest(db)
    # Check recovered state in a second process, including pre-module profiles.
    verified, _, _ = run([args.verify, db])
    require(before == digest(db), "open mutated journal")
    stats = inspect(db, raw)
    require(json.loads(verified)["confirmed"] == stats["followed"], "ledger != state")
    return dict(seed=seed, mode=mode, ms=ms, rss_kib=rss, digest=before,
                observations=hashlib.sha256(raw).hexdigest(), **stats)


def duplicate(a, b):
    ignore = {"ms", "rss_kib"}
    require({k: v for k, v in a.items() if k not in ignore}
            == {k: v for k, v in b.items() if k not in ignore}, ("replay mismatch", a, b))


def main():
    parser = argparse.ArgumentParser()
    for arg in ["stock", "main", "verify", "joint"]:
        parser.add_argument("--"+arg, type=Path, required=True)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    for seed in (range(113001, 113003) if args.pilot else range(113101, 113113)):
        with tempfile.TemporaryDirectory(prefix="n113-") as dirpath:
            tmp = Path(dirpath)
            off = one(tmp, args, seed, "OFF")
            duplicate(off, one(tmp, args, seed, "OFF", "stock", stock=True))
            if seed % 2:
                d = one(tmp, args, seed, "D")
                e = one(tmp, args, seed, "E")
            else:
                e = one(tmp, args, seed, "E")
                d = one(tmp, args, seed, "D")
            # MockMind does not emit explicit link syntax. D must coincide
            # with stock A in this negative control. B prioritizes recency
            # within rotated authors; E prioritizes cited / liked posts.
            old_a = one(tmp, args, seed, "A", "stock", stock=True)
            duplicate(d, {**old_a, "mode": "D"})
            b = one(tmp, args, seed, "B", "stock", stock=True)
            duplicate(d, one(tmp, args, seed, "D", "repeat"))
            duplicate(e, one(tmp, args, seed, "E", "split"))
            # Lose a response: the original journal remains readable. Deliberately
            # substitute the source in a disposable copy, leaving actor/decision.
            with sqlite3.connect(tmp/"Drepeat.db") as c:
                seq = d["trace"]["follow_seq"]
                c.execute("""update events set payload=json_set(payload,
                          '$.actions[0].follow_origin.post', 4294967295) where seq=?""", (seq,))
            run([args.verify, tmp/"Drepeat.db"], expect=False)
            run([args.verify, tmp/"D.db"])
            raw, _, _ = run([args.joint, tmp/"joint.db", str(seed), f"j113-{seed}"])
            joint = json.loads(raw)
            require(joint["seed"] == seed and len(set(joint["popular"])) == 1
                    and len(set(joint["rotate"])) == 4, "unmatched inventory")
            print(json.dumps(dict(seed=seed, off=off, d=d, e=e, b=b, joint=joint,
                                  checks=["stock=off", "A=D", "D=D", "E=E21+21", "tamper denied"]),
                             ensure_ascii=False, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
