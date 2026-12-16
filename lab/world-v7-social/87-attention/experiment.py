"""Real Sim runs; never takes a user database. Python 3.11+, repo root."""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, "lab/world-v6/80-social")
from study import collect, digest, journal

HERE = Path(__file__).resolve().parent
BIN = Path(os.environ.get("CARGO_TARGET_DIR", "target")) / "release" / "examples"
DAY, N = 1440, 60
END = DAY * 90
POLICIES = ("OFF", "A", "B", "C", "D", "E", "F")
SERVICES = ("x", "threads", "instagram", "tiktok", "youtube", "telegram", "discord")
ACTIONS = {"post", "follow", "unfollow", "like", "comment", "repost"}


def run(seed, mode, split=False):
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "world.db"
        args = [BIN / "attention87", db, str(seed), mode]
        obs = []
        for phase in (["first", "resume"] if split else ["full"]):
            data = subprocess.check_output(args + [phase])
            obs.extend(map(json.loads, data.splitlines()))
        return journal(db), obs


def events(rows):
    posts, follows, totals = {}, {}, Counter()
    network, paid, meetings = set(), defaultdict(list), defaultdict(list)
    labels = defaultdict(list)
    for seq, at, _, _, payload in rows:
        ev = json.loads(payload)
        who = ev.get("id")
        if ev["type"] == "payday":
            paid[who].append([seq, at, ev["amount_minor"]])
        effects = list(ev.get("effects", []))
        for action in ev.get("actions", []):
            prim = action["primitive"]
            if prim["kind"] in ACTIONS:
                network.add(who)  # even attempted public activity disqualifies the offline example
            if not action["ok"]:
                continue
            effects.extend(action["effects"])
            if prim["kind"] == "meet" and any(i == prim["who"] for i, _ in action["effects"]):
                meetings[who].append([seq, at, prim["who"]])
                meetings[prim["who"]].append([seq, at, who])
                totals["meetings"] += 1
            if prim["kind"] == "spend_time" and prim["activity"] == "sleep":
                totals["rest"] += action["minutes"]
            if prim["kind"] == "post":
                totals["publish_minutes"] += action["minutes"]
            if src := action.get("follow_origin"):
                pid = src["post"]
                author = src["author"]
                assert src["reader"] == who != author == posts[pid]["author"]
                assert src["published"] == posts[pid]["published"] <= src["week"] < at <= END
                assert action["effects"] == [[who, {"type": "follow", "target": author}]]
                assert action["minutes"] == 2 and prim == {"kind": "follow", "who": author}
                assert posts[pid]["seq"] < seq and (who, src["week"]) not in follows
                follows[who, src["week"]] = (seq, at, pid)
        for actor, effect in effects:
            if effect["type"] == "post":
                pid = effect["id"]
                assert pid not in posts
                posts[pid] = dict(author=actor, seq=seq, published=at, topic=effect["topic"])
                totals["external_estimate"] += effect["new_followers"]
                totals["estimated_likes"] += effect["likes"]
            if effect["type"] != "life":
                continue
            rec = effect["record"]
            if rec["change"] == "calendar" and rec.get("attended") and actor < rec["other"]:
                meetings[actor].append([seq, at, rec["other"]])
                meetings[rec["other"]].append([seq, at, actor])
                totals["meetings"] += 1
            if rec["change"] == "week":
                labels[actor].extend(t for t, label in rec["days"] if "Лента" in label)
                totals["work_days"] += sum(x.startswith("Работа") for _, x in rec["days"])
            if rec["change"] == "session":
                entry = rec["entry"]
                if entry["activity"] == "sleep":
                    totals["rest"] += entry["minutes"]
                if entry["activity"] in {"walk", "games", "sport", "book", "series", "party"}:
                    totals["hobby"] += entry["minutes"]
    return posts, follows, totals, network, paid, meetings, labels


def repeats(group, days, via_follow):
    """One pair per reader/account. The origin must have a full observation window."""
    lag = days * DAY
    eligible, success, witnesses = 0, 0, []
    for reads in group.values():
        source = next((x for x in reads if x["confirmed"]), None) if via_follow else reads[0]
        if source is None:
            continue
        cutoff = source["end"] + lag
        if cutoff > END:
            continue
        eligible += 1
        for x in reads:
            if (x["post"] != source["post"] and x["published"] > source["end"]
                    and x["start"] >= cutoff and x["end"] <= END):
                assert not via_follow or x["following"]
                success += 1
                witnesses.append([source, x])
                break
    return eligible, success, witnesses


def analyze(seed, mode, rows, obs):
    posts, follows, total, network, paid, meetings, labels = events(rows)
    slots, seen, links = set(), set(), set()
    by_author, service, cost_by_app = Counter(), Counter(), Counter()
    services, themes = defaultdict(set), defaultdict(set)
    by_pair, reads = defaultdict(list), []
    actors, subscribers, fans = set(), set(), set()
    follows_author = set()
    unique = set()
    for raw in obs:
        reader, week, start = raw["reader"], raw["week"], raw["start"]
        item = raw["choice"]
        assert reader % 7 and 0 < reader <= N
        key = reader, week
        assert key not in slots and week <= start
        if start >= week + DAY:
            assert item["budget"] == 0 and not item["offered"] and not item["read"]
            total["overrun"] += 1
        slots.add(key)
        assert 0 <= item["budget"] <= 8
        if not item["budget"]:
            total["no_time"] += 1
        offered = item["offered"]
        assert len(offered) <= 5 and len(offered) == len(set(offered))
        assert all(week - 7 * DAY < posts[p]["published"] <= week
                   and posts[p]["author"] != reader for p in offered)
        if item["opened"]:
            total["opened"] += 1
        x = item["read"]
        if not x:
            assert key not in follows
            continue
        pid = x["post_id"]
        account = x["account_id"]
        author = posts[pid]["author"]
        assert pid in offered and item["opened"] and (reader, pid) not in seen
        seen.add((reader, pid))
        name, fmt, cost = raw["medium"]
        assert name == SERVICES[x["app_id"] - 1] and account == 8 * author + x["app_id"]
        assert cost == x["cost_minutes"] and cost > 0
        assert cost + 2 * x["request_follow"] <= item["budget"] <= 8
        assert week <= start < start + cost <= END
        assert start % DAY >= 360 and start % DAY + cost + 2 * x["request_follow"] <= 1320
        pair = reader, account
        prior = by_pair.get(pair)
        assert x["prior_post"] == (prior[-1]["post"] if prior else None)
        assert x["following"] == (pair in links)
        assert x["request_follow"] == (key in follows)
        event = None
        if x["request_follow"]:
            event, at, origin = follows[key]
            assert at == start + cost and pid == origin == item["recommendation"]
            assert mode != "D" or (prior and prior[-1]["post"] != pid)
            assert pair not in links and (reader, author) not in follows_author
            links.add(pair)
            follows_author.add((reader, author))
            subscribers.add(reader)
        read = dict(reader=reader, post=pid, app=name, account=account, format=fmt, **posts[pid],
                    start=start, end=start + cost, budget=item["budget"],
                    confirmed=event, following=x["following"])
        by_pair[pair].append(read)
        reads.append(read)
        actors.add(reader)
        unique.add((reader, author))
        by_author[author] += 1
        themes[reader].add(posts[pid]["topic"])
        if posts[pid]["topic"] == raw["favorite"]:
            fans.add(reader)
        service[name] += 1
        cost_by_app[name] += cost + 2 * x['request_follow']
        services[reader].add(name)
        total["read_minutes"] += cost
    assert len(links) == len(follows) and (not obs if mode == "OFF" else bool(obs))
    creators = {p["author"] for p in posts.values()}
    offline = sorted(set(range(7, N + 1, 7)) - network - actors)
    proof = []
    for i in offline:
        # Do not claim the generic weekly "feed" label is an observed reading,
        # but also avoid a witness window that contains such an ambiguity.
        for day in range(0, 77, 7):
            a, b = day * DAY, (day + 7) * DAY
            income = [x for x in paid[i] if a <= x[1] < b]
            visits = [x for x in meetings[i] if a <= x[1] < b]
            if income and visits and not any(a <= t < b for t in labels[i]):
                proof.append(dict(reader=i, interval=[a,b], paid=income, met=visits,
                                  feed_labels_90d=len(labels[i])))
                break
    total.update(dict(slots=len(slots), authors=len(creators), posts=len(posts),
                      subscriptions=len(follows), readers=len(actors), read_only=len(actors - network),
                      no_new_follow=len(actors - subscribers),
                      inactive=N - len(network | actors), opted_out_no_actions=len(offline),
                      no_reads=len(creators - set(by_author)),
                      no_audience=len(creators - {a for _, a in follows_author}),
                      reached=len(by_author), reads=len(reads), unique_author_pairs=len(unique),
                      account_pairs=len(by_pair), favorite_readers=len(fans),
                      reader_topics=sum(len(t) for t in themes.values()),
                      both=sum({"tiktok", "youtube"} <= s for s in services.values()),
                      top=sum(v for _, v in by_author.most_common(math.ceil(len(creators) / 10))),
                      total_minutes=total["read_minutes"] + 2 * len(links)))
    chains = {}
    for prefix in ["follow", "read"]:
        for days in [7, 30]:
            den, num, cases = repeats(by_pair, days, prefix == "follow")
            total[prefix + "_eligible" + str(days)] = den
            total[prefix + "_repeat" + str(days)] = num
            chains[prefix + str(days)] = cases
    record = dict(seed=seed, mode=mode, initial=digest(rows[:N + 1]),
                  events=digest(rows), decisions=digest(obs), metrics=dict(sorted(total.items())),
                  services={x:service[x] for x in SERVICES},
                  cost_by_app={x:cost_by_app[x] for x in SERVICES})
    assert sum(cost_by_app.values()) == total["total_minutes"]
    return record, dict(offline=proof, reads=reads, chains=chains)


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def examples(seed, evidence):
    c = evidence["C"]
    both = next((i for i in range(1, N+1)
                 if {"tiktok","youtube"} <= {x["app"] for x in c["reads"] if x["reader"]==i}), None)
    second = evidence["D"]["chains"]["follow7"]
    chain = second[0] if second else []
    return dict(seed=seed,
                c_follow7=c["chains"]["follow7"][:1],
                d_follow7=[x for x in evidence["D"]["reads"]
                           if chain and x["reader"]==chain[0]["reader"] and x["account"]==chain[0]["account"]],
                c_offline=c["offline"][:1],
                c_two_services=[x for x in c["reads"] if x["reader"]==both])


def series(first, count, out):
    records, example = [], []
    for seed in range(first, first + count):
        block, evidence = {}, {}
        for mode in POLICIES:
            record, proof = analyze(seed, mode, *run(seed, mode))
            records.append(record)
            block[mode] = record
            evidence[mode] = proof
            if mode == "A":
                assert analyze(seed, mode, *run(seed, mode))[0] == record, ("A/A", seed)
        assert len({row["initial"] for row in block.values()}) == 1
        if seed == first:
            for mode in POLICIES:
                assert analyze(seed, mode, *run(seed, mode, True))[0] == block[mode], ("split", seed, mode)
        print(seed, "initial A/A OK", [row["metrics"]["follow_repeat7"] for row in block.values()], flush=True)
        example.append(examples(seed, evidence))
    dump(out / f"worlds-{first}.json", records)
    witness = {k:next((dict(seed=e["seed"], trace=e[k]) for e in example if e[k]), None)
               for k in ("c_follow7", "d_follow7", "c_offline", "c_two_services")}
    dump(out / f"chains-{first}.json", witness)


def baseline():
    expected = {"OFF":(0,0,0,0,0,62), "A":(241,482,73,67,12,76),
                "B":(270,544,82,78,18,57), "C":(326,653,116,111,25,71)}
    old = Path(os.environ["BASE_80"])
    new = BIN / "social80"
    with tempfile.TemporaryDirectory() as tmp:
        for mode in expected:
            before = None
            for j, exe in enumerate((old,new)):
                db = Path(tmp)/f"{mode}-{j}.db"
                obs = subprocess.check_output([exe,db,"87000","60","90"],env=dict(os.environ,AIWORLD_SOCIAL=mode))
                rows = journal(db)
                m = collect(87000, mode, rows, [json.loads(x) for x in obs.splitlines()])[0]
                assert tuple(m[k] for k in ["reads","minutes","follows","eligible7","return7","meetings"])==expected[mode]
                subprocess.check_call([old if j else new,db,"validate"])
                assert rows == journal(db)
                if not j:
                    before = m
                else:
                    assert before == m
                if mode == "OFF":
                    assert run(87000,mode)==(rows,[])
            print(mode, m["journal"], "old/new and cross-open OK")


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    args = argparse.ArgumentParser()
    args.add_argument("part",choices=["baseline","pilot","holdout","confirm"])
    args.add_argument("--out",type=Path,default=Path("target/attention87"))
    a = args.parse_args()
    if a.part=="baseline":
        return baseline()
    a.out.mkdir(exist_ok=True,parents=True)
    first,n = dict(pilot=(87000,4),holdout=(87101,12),confirm=(87201,12))[a.part]
    series(first,n,a.out)


if __name__=="__main__":
    main()
