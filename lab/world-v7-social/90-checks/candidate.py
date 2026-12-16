"""Read-only checker for a *specified synthetic exercise* on a future candidate.

The input is a normalized observation, not a replacement world log. A row consists
of the sent request, its result and ONLY newly appended journal events. See TRACE.md.
"""
from collections import Counter
import unicodedata

from desktop import require
from journal import is_id, digest
from platforms import catalog, services


def contains_text(record, text):
    if isinstance(record, dict):
        return any(contains_text(item, text) for item in record.values())
    if isinstance(record, list):
        return any(contains_text(item, text) for item in record)
    return isinstance(record, str) and text in record


def nat(n):
    return type(n) is int and 0 <= n < 2**53


def check_account_map(accounts, ids, new_app):
    names, numbers = set(), set()
    for tag, a in accounts.items():
        require(is_id(a["account_id"]) and a["account_id"] not in numbers, "account ID")
        numbers.add(a["account_id"])
        require(is_id(a["owner_id"]) and a["owner_kind"] == "resident", "account owner")
        app = {"1": ids["x"], "2": ids["threads"], "8": new_app}[tag[0]]
        require(a["app_id"] == app and a["status"] == "live", "account app")
        handle = (app, unicodedata.normalize("NFKC", a["handle"].strip().lstrip("@")).casefold())
        require(handle[1] and handle not in names, "duplicate handle")
        names.add(handle)
    require(accounts["11"]["handle"] == accounts["21"]["handle"], "same nick not tested")
    identities = {n: {a["owner_id"] for tag, a in accounts.items() if tag[1:] == n} for n in "1234567"}
    require(all(len(group) == 1 for group in identities.values())
            and len(set.union(*identities.values())) == 7, "resident linkage")


def check(t):
    world, roles, product = t["world_id"], t["accounts"], t["new_app"]
    require(set(roles) == set("11 12 13 14 17 21 23 24 25 26 81 82".split()), "role matrix")
    require(isinstance(world, str) and world, "missing world")
    ids = catalog(t["apps"])
    require(is_id(product["app_id"]) and product["app_id"] not in {a["app_id"] for a in t["apps"]}
            and product["owner_kind"] == "resident" and product["owner_id"] == roles["11"]["owner_id"]
            and product["status"] == "live" and is_id(product["price_minor"])
            and product["name"] and "publish" in product["capabilities"], "resident product")
    check_account_map(roles, ids, product["app_id"])
    service_keys = services(ids, t["services"], world)
    a = {k: v["account_id"] for k, v in roles.items()}
    users = {k: v["owner_id"] for k, v in roles.items()}
    pub, limited, copy, fresh = (t["posts"][key] for key in ("public", "limited", "cross", "new"))
    post_ids = [p["post_id"] for p in (pub, limited, copy, fresh)]
    require(all(map(is_id, post_ids)) and len(set(post_ids)) == 4, "post ID")
    for p, k, vis, origin in ((pub, "11", "public", None), (limited, "11", "followers", None),
                             (copy, "21", "public", pub["post_id"]), (fresh, "81", "public", None)):
        require(p["account_id"] == a[k] and p["app_id"] == roles[k]["app_id"], "post owner")
        require(p["visibility"] == vis and p["origin_post_id"] == origin and p["text"]
                and nat(p["created_minute"]) and p["expires_minute"] is None, "post projection")

    revision, previous = t["start_revision"], -1
    seen, actions = {}, {}
    end, spent = {}, Counter()
    require(nat(revision), "revision")
    for step in t["steps"]:
        label = step["label"]
        require(label not in actions, "duplicate label")
        q, r, events = step["request"], step["result"], step["events"]
        require(q["world_id"] == world == step["event_world_id"], "world mismatch")
        rid = q["request_id"]
        require(isinstance(rid, str) and rid, "request ID")
        if rid in seen:
            require(not events and seen[rid] == digest([q, r]) and label == "retry_payment", "replayed payment")
            actions[label] = None
            continue
        seen[rid] = digest([q, r])
        require(q["expected_revision"] == revision and nat(r["revision"]), "revision")
        require(is_id(q["target_id"]) and is_id(q["actor_account_id"]), "target ID")
        require(nat(r["cost_minutes"]) and nat(r["amount_minor"]), "non-integer cost")
        require(type(r["accepted"]) is bool and r["event_ids"] == [e["event_id"] for e in events], "event binding")
        if not r["accepted"]:
            require(not events and r["reason"] and r["revision"] == revision and
                    r["cost_minutes"] == r["amount_minor"] == 0, "side effect on refusal")
            require((label, r["reason"]) in (("like_again", "already_liked"), ("closed_write", "app_closed")),
                    "wrong refusal")
            actions[label] = (q, None)
            continue
        require(len(events) == 1 and r["revision"] > revision, "wrong effect count")
        revision = r["revision"]
        e = events[0]
        require(is_id(e["actor_account_id"]) and is_id(e["target_id"]), "event role ID")
        require(is_id(e["event_id"]) and e["event_id"] > previous, "event ID")
        previous = e["event_id"]
        require(all(e[k] == q[k] for k in ("actor_account_id", "kind", "target_kind", "target_id")),
                "request owner/target")
        tag, = [k for k, n in a.items() if e["actor_account_id"] == n]
        require(is_id(e["app_id"]) and e["app_id"] == roles[tag]["app_id"], "service mismatch")
        for k in ("parent_id", "origin_post_id", "text"):
            require(e[k] == q["payload"].get(k), "unknown comment" if k == "parent_id" else "payload")
        require(e["visibility"] in ("private", "public", "followers", "group"), "visibility")
        # One game day in this controlled exercise. Share the budget across accounts.
        who = users[tag]
        require(nat(e["at_minute"]) and e["at_minute"] >= end.get(who, 0), "overlap across accounts")
        end[who] = e["at_minute"] + r["cost_minutes"]
        spent[who] += r["cost_minutes"]
        budget = t["available_minutes"][str(who)]
        require(nat(budget) and end[who] <= 1440 and spent[who] <= budget <= 1440, "time budget")
        require((q["kind"] == "pay") == (r["amount_minor"] > 0), "payment amount")
        actions[label] = (q, e)

    def take(label, kind, tag, target_kind, target, accepted=True):
        q, e = actions.pop(label)
        require((q["kind"], q["actor_account_id"], q["target_kind"], q["target_id"], e is not None)
                == (kind, a[tag], target_kind, target, accepted), "wrong action: " + label)
        return q["payload"], e

    links = set()
    for subscriber, author in (("12", "11"), ("13", "11"), ("14", "11"), ("23", "21"),
                               ("24", "21"), ("25", "21"), ("26", "21")):
        take("follow_"+subscriber, "follow", subscriber, "account", a[author])
        links.add((users[subscriber], a[author]))
    for p, label, tag in ((pub, "public", "11"), (limited, "limited", "11"), (copy, "cross", "21"), (fresh, "new", "81")):
        body, event = take(label, "quote" if label == "cross" else "publish", tag, "post", p["post_id"])
        require(event["text"] == body["text"] == p["text"] and event["visibility"] == p["visibility"]
                and event["at_minute"] == p["created_minute"] and event["origin_post_id"] == p["origin_post_id"],
                "posted material")
    post = pub["post_id"]
    take("like", "like", "13", "post", post)
    take("like_again", "like", "13", "post", post, False)
    take("unlike", "unlike", "13", "post", post)
    _, comment = take("comment", "comment", "13", "post", post)
    parent = comment["event_id"]
    _, reply = take("reply", "reply", "14", "comment", parent)
    require(reply["parent_id"] == parent and reply["event_id"] > parent
            and reply["text"] and comment["text"], "unknown comment")
    body, shared = take("share", "share", "12", "post", limited["post_id"])
    require(body["recipient_account_id"] == shared["recipient_account_id"] == a["17"]
            and shared["visibility"] == "private", "private share")
    take("revoke", "unfollow", "12", "account", a["11"])
    for kind, actor in (("prototype", "11"), ("launch", "11"), ("join", "82"),
                        ("pay", "82"), ("close", "81")):
        take(kind, kind, actor, "app", product["app_id"])
    later = actions["closed_write"][0]
    require(later["target_id"] not in post_ids and later["payload"]["text"], "duplicate publication")
    take("closed_write", "publish", "81", "post", later["target_id"], False)
    require(actions.pop("retry_payment") is None and not actions, "extra/replaced request")
    steps = {s["label"]: s for s in t["steps"]}
    def ordered(*labels):
        positions = [list(steps).index(k) for k in labels]
        require(positions == sorted(positions), "wrong sequence")
    ordered("public", "like", "like_again", "unlike", "comment", "reply")
    ordered("follow_12", "limited", "share", "pay", "retry_payment", "revoke", "close")
    ordered("follow_12", "follow_13", "follow_14", "follow_23", "follow_24", "follow_25", "follow_26", "public")
    ordered("public", "cross", "prototype")
    ordered("reply", "share")
    ordered("prototype", "launch", "join", "new", "pay", "retry_payment", "close", "closed_write")
    require(steps["retry_payment"]["request"] == steps["pay"]["request"]
            and steps["pay"]["result"]["amount_minor"] == product["price_minor"], "payment replay key")
    require(all(steps[k]["result"]["cost_minutes"] > 0 for k in
                ("public", "limited", "cross", "new", "prototype", "launch", "join")), "free action")
    require(steps["join"]["request"]["payload"]["voluntary"] is True, "forced adoption")
    wallets, amount = t["wallets"], product["price_minor"]
    require(all(nat(value) for row in wallets.values() for value in row)
            and wallets["before"][0]-wallets["paid"][0] == wallets["paid"][1]-wallets["before"][1] == amount
            and wallets["retry"] == wallets["reopened"] == wallets["paid"]
            and all(len(row) == 2 for row in wallets.values()), "double payout")
    require(t["payouts_minor"] == [amount], "omitted payment")
    before = t["reads"]["before"]
    require(before["world_id"] == world and before["revision"] == steps["pay"]["result"]["revision"], "read origin")
    require(sorted(map(tuple, before["pairs"])) == sorted(links) and before["links"] == len(links)
            and before["unique_known"] == len({x for x, _ in links}) and before["unique_total"] is None,
            "audience mismatch")
    require(before["first_only"] == [[users["12"], a["11"]]], "implicit second follow")
    require(before["likes"] == [1, 1, 0], "double like")
    require(before["public_reposts"] == 0 and before["public_shares"] == 0, "private share counted")
    require(before["approved_text"] == limited["text"] and before["public_posts"] == [post]
            and before["recipient_posts"] == [post] and before["recipient_share_contents"] == {}
            and before["old_notification"] == limited["text"], "restricted post")
    require(before["app_status"] == "live" and before["member_posts"] == [fresh["post_id"]]
            and before["founder_posts"] == [fresh["post_id"]], "new network")
    require(before == t["reads"]["reopened"] == t["visible"]["before"] == t["visible"]["reopened"],
            "restore mismatch")
    after = t["reads"]["revoked"]
    require(not contains_text(after, limited["text"]), "leaked body")
    require(after["world_id"] == world and after["revision"] == steps["revoke"]["result"]["revision"]
            and sorted(map(tuple, after["pairs"])) == sorted(links - {(users["12"], a["11"])})
            and after["old_notification"] == {} and after["forwarded_link"] == {}
            and after == t["visible"]["revoked"] == t["reads"]["revoked_reopened"]
            and after == t["visible"]["revoked_reopened"], "stale access")
    require(t["closed"]["writable"] is False, "negative visibility")
    require(t["closed"]["status"] == "closed"
            and t["closed"]["archive"] == [fresh["post_id"]] and t["closed"] == t["closed_reopened"],
            "closed product")
    return dict(services=service_keys, links=len(links), unique_known=len({x for x, _ in links}),
                spent_minutes=dict(spent), payments_minor=[amount], revision=revision)
