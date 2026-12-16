"""Reference ledger for the specific fresh MockMind path, not an alternate game."""
from collections import Counter, defaultdict
import hashlib
import json

from desktop import require


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def is_id(n):
    return type(n) is int and 0 < n < 2**53


def reconcile(rows, world):
    """Sequential order matters: game minutes are not monotone across residents."""
    people = {r["id"]: r for r in world["residents"]}
    require(len(people) == len(world["residents"]) and all(map(is_id, people)), "resident IDs")
    posts, follows, receipts = {}, defaultdict(set), defaultdict(list)
    external, known = Counter(), Counter()
    starts, weekly, used = {}, {}, set()
    posting_minutes = 0
    for seq, e in enumerate(rows, 1):
        require(is_id(e["seq"]) and e["seq"] == seq, "gap in journal")
        who, t, p = e["subject"], e["t"], e["payload"]
        if e["kind"] == "reflected":
            starts[who] = weekly[who] = t
        if e["kind"] != "action_resolved":
            continue
        require(is_id(who) and p["id"] == who and who in people, "action owner")
        for a in p["actions"]:
            require(type(a["minutes"]) is int and a["minutes"] >= 0, "action minutes")
            primitive = a["primitive"]
            deltas = [(subject, value) for subject, value in a["effects"] if value["type"] in ("post", "follow")]
            kind, src = primitive["kind"], a.get("follow_origin")
            group_post = kind == "society" and primitive["op"] == "publish"
            if group_post:
                kind = "post"
            if not (a["ok"] and kind in ("post", "follow")):
                require(not deltas and src is None, "phantom effect")
                continue
            require(a["ok"] is True and len(deltas) == 1 and deltas[0][0] == who, "effect owner")
            delta = deltas[0][1]
            require(delta["type"] == kind, "effect mismatch")
            if kind == "post":
                pid = delta["id"]
                require(is_id(pid) and pid not in posts, "post ID")
                require((group_post or delta["text"] == primitive["text"]) and src is None, "publication text")
                require(a["minutes"] == min(90, 15 + len(delta["text"]) // 12), "publication time")
                require(all(type(delta[k]) is int and delta[k] >= 0 for k in
                            ("likes", "comments", "new_followers")), "estimated count")
                posting_minutes += a["minutes"]
                posts[pid] = dict(delta, author=who, seq=seq, t=t, group=group_post)
                external[who] += delta["new_followers"]
                continue
            target = primitive["who"]
            require(is_id(target) and target in people and target != who and target == delta["target"], "follow target")
            require(target not in follows[who], "duplicate follow")
            follows[who].add(target)
            known[target] += 1
            if src is None:
                continue
            post_id = src["post"]
            require(is_id(post_id) and post_id in posts, "unknown origin")
            post = posts[post_id]
            require(src["reader"] == who and src["author"] == post["author"] == target, "origin owner")
            week = weekly[who]
            require(src["published"] == post["t"] and src["week"] == week
                    and 0 <= week - post["t"] < 7*1440 and week < t < week+1440, "origin time")
            require(src["decision"] == f"follow:{who}:{target}:{post_id}:{post['t']}:{week}:{t}", "decision")
            # In this version only a successful post-origin follow leaves such a gap.
            gap = t - starts[who]
            require(len(p["actions"]) == len(a["effects"]) == 1 and a["price"] is None
                    and a["minutes"] == 2 and gap == 2 + min(400, len(post["text"]))//100
                    and gap + a["minutes"] <= 8 and (who, week) not in used, "slot budget")
            used.add((who, week))
            receipts[post_id].append(dict(reader=who, seq=seq, t=t, gap=gap, minutes=a["minutes"]))
        starts[who] = t + sum(a["minutes"] for a in p["actions"])
    for rid, r in people.items():
        require(r["followers"] == known[rid] + external[rid], f"audience {rid}")
        require(sorted(r["following"]) == sorted(follows[rid]), f"outgoing {rid}")
    require([p["id"] for p in world["posts"]] == list(posts)[::-1][:60], "snapshot window")
    for p in world["posts"]:
        require(all(posts[p["id"]][k] == p[k] for k in ("author", "text", "topic", "likes", "comments"))
                and people[p["author"]]["name"] == p["author_name"], "snapshot post")
    summary = dict(seed=world["seed"], journal_sha256=digest(rows), digest=world["digest"],
                   head=len(rows), posts=len(posts), author_minutes=posting_minutes,
                   group_posts=sum(p["group"] for p in posts.values()),
                   snapshot_posts=len(world["posts"]), snapshot_proven_origins=0,
                   follows=sum(known.values()), estimated_extra_followers=sum(external.values()),
                   post_follows=len(used), posts_with_follows=len(receipts), follow_minutes=2*len(used),
                   inferred_read_gap_minutes=sum(r["gap"] for rs in receipts.values() for r in rs))
    return posts, receipts, people, summary


def compare_wire(rows, pages):
    """Require a fresh response trace, not an independent request made by this checker."""
    seen = set()
    for page in pages:
        require(page["head_seq"] == len(rows), "wrong head")
        for event in page["events"]:
            seq = event["seq"]
            require(is_id(seq) and seq <= len(rows), "wire ID")
            logged = rows[seq - 1]
            require(all(logged[k] == event[k] for k in ("seq", "t", "kind", "subject")), "wire header")
            # The server may redact discovery payloads; compare only the social actions.
            if event["kind"] == "action_resolved":
                def social(p):
                    return (p["id"], [(a["primitive"], a["ok"], a["minutes"], a["price"], a.get("follow_origin"),
                                       [(w, f) for w, f in a["effects"] if f["type"] in ("post", "follow")])
                                      for a in p["actions"]])
                require(social(event["payload"]) == social(logged["payload"]), "wire action")
            seen.add(seq)
    require(seen and len(seen) == len(rows), "partial history")
    return dict(requests=len(pages), total=sum(len(p["events"]) for p in pages), unique=len(seen))
