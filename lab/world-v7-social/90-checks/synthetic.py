"""Deliberately small *invented* input; never imported by the game or passed as evidence."""
from copy import deepcopy

from candidate import check
from desktop import require


def exercise(offset=0):
    world = f"fixture-{offset}"
    names = ["X (Twitter)", "Threads", "Instagram", "TikTok", "YouTube", "Telegram", "Discord"]
    keys = ["x", "threads", "instagram", "tiktok", "youtube", "telegram", "discord"]
    apps = [dict(app_id=offset+i, name=name, owner_kind="system", owner_id=None, version=1,
                 status="live", service_key=key, capabilities=["follow"])
            for i, (key, name) in enumerate(zip(keys, names), 1)]
    a = {role: int(role)+offset for role in "11 12 13 14 17 21 23 24 25 26 81 82".split()}
    accounts = {role: dict(account_id=n, app_id=offset+int(role[0]), owner_kind="resident",
                           owner_id=int(role[1])+offset, handle="hero"+role[1], display_name="Ася "+role[1],
                           bio="", visibility="public", status="live") for role, n in a.items()}
    asks, rev, minute = [], 40, 50
    app = 8 + offset
    posts = {}

    def send(label, kind, actor, target, target_kind="post", payload=None, *, accepted=True,
             visibility="private", minutes=1, price=0):
        nonlocal rev, minute
        body = payload or {}
        q = dict(world_id=world, request_id="r"+str(len(asks)), expected_revision=rev,
                 actor_account_id=a[actor], kind=kind, target_kind=target_kind, target_id=target, payload=body)
        events = []
        if accepted:
            rev += 1
            event = dict(event_id=offset+rev, at_minute=minute, actor_account_id=a[actor],
                         app_id=accounts[actor]["app_id"], kind=kind, target_kind=target_kind,
                         target_id=target, parent_id=body.get("parent_id"), origin_post_id=body.get("origin_post_id"),
                         text=body.get("text"), visibility=visibility)
            if "recipient_account_id" in body:
                event["recipient_account_id"] = body["recipient_account_id"]
            events.append(event)
            minute += minutes
        r = dict(accepted=accepted, reason=None if accepted else ("app_closed" if label == "closed_write" else "already_liked"), revision=rev,
                 cost_minutes=minutes if accepted else 0, amount_minor=price,
                 event_ids=[e["event_id"] for e in events])
        asks.append(dict(label=label, request=q, result=r, event_world_id=world, events=events))
        return offset + rev

    def publish(label, actor, pid, text, visibility="public", origin=None):
        posts[label] = dict(post_id=pid+offset, app_id=accounts[actor]["app_id"], account_id=a[actor],
                            format="short_text", created_minute=minute, visibility=visibility, text=text,
                            origin_post_id=origin, expires_minute=None)
        send(label, "quote" if origin else "publish", actor, pid+offset, visibility=visibility, minutes=6,
             payload=dict(text=text, origin_post_id=origin))

    for role in ("12", "13", "14", "23", "24", "25", "26"):
        send("follow_"+role, "follow", role, a[role[0]+"1"], "account")
    public, private = offset+101, offset+102
    publish("public", "11", 101, "Читаем вместе")
    publish("limited", "11", 102, "Не для общей ленты", "followers")
    send("like", "like", "13", public)
    send("like_again", "like", "13", public, accepted=False)
    send("unlike", "unlike", "13", public)
    parent = send("comment", "comment", "13", public, payload=dict(text="Когда?"), visibility="public")
    send("reply", "reply", "14", parent, "comment", dict(text="Завтра.", parent_id=parent), visibility="public")
    send("share", "share", "12", private, payload=dict(recipient_account_id=a["17"]))
    publish("cross", "21", 103, "Уточню здесь", origin=public)
    send("prototype", "prototype", "11", app, "app", minutes=26)
    send("launch", "launch", "11", app, "app", minutes=9)
    send("join", "join", "82", app, "app", dict(voluntary=True))
    publish("new", "81", 104, "Встреча у фонтана")
    send("pay", "pay", "82", app, "app", price=175)
    asks.append(dict(deepcopy(asks[-1]), label="retry_payment", events=[]))
    pairs = [[n+offset, a["11"]] for n in (2, 3, 4)] + [[n+offset, a["21"]] for n in (3, 4, 5, 6)]
    before = dict(world_id=world, revision=rev, links=7, unique_known=5, unique_total=None,
                  pairs=pairs, first_only=pairs[:1], likes=[1, 1, 0], public_reposts=0, public_shares=0,
                  approved_text="Не для общей ленты", public_posts=[public], recipient_posts=[public], recipient_share_contents={},
                  old_notification="Не для общей ленты", app_status="live", member_posts=[104+offset],
                  founder_posts=[104+offset])
    send("revoke", "unfollow", "12", a["11"], "account")
    revoked = dict(world_id=world, revision=rev, pairs=pairs[1:], old_notification={}, forwarded_link={})
    send("close", "close", "81", app, "app")
    send("closed_write", "publish", "81", 105+offset, payload=dict(text="Ещё заметка"), accepted=False)
    reads = dict(before=before, reopened=deepcopy(before), revoked=revoked, revoked_reopened=deepcopy(revoked))
    closed = dict(status="closed", writable=False, archive=[104+offset])

    runs = [
        dict(search={"Twitter": [1+offset], "X": [1+offset]}, before=[2, 3, 4], after=[2, 3, 4],
             original=dict(post_id=301, account_id=11, replies=[401]), opened_author=11,
             quote=dict(post_id=302, account_id=13, origin_post_id=301, replies=[402])),
        dict(question=dict(comment_id=504, actor=11, contacts=[15]), reply=dict(parent_id=504, actor=15),
             instagram_readers=[2], before=[3], after_ig_follow=[3], new_ig_reader=2),
        dict(album=[210, 211], grid=[210, 211], reels=[214], story=212,
             at_1439=[210, 211, 212], at_1440=[210, 211], allowed=[210], after_revoke=[]),
        dict(creator=45, follows=[43], by_interest=[220], clip=220, response_origin=220, response_clip=221,
             skip=[9, 4], complete=[4, 9], respond=[2, 4]),
        dict(short_channel=51, long_channel=51, archive=231, search_hits=[231],
             recent=[232], playlist=[231, 232], replay_of=240, live_id=240),
        dict(recipient=63, private_chat=[63, 61], discussion_members=[63], subscribers=[63],
             author=61, channel_writers=[61], forward_link=245, after_revoke=[], unauthorized_publish_events=[]),
        dict(invitee=73, server_members=[71, 73], rooms_after_invite=[256], open_room=256, locked_room=257,
             rooms_after_role=[256, 257], voice_participants=[71, 73], voice_start=720, voice_end=735),
    ]
    probes = {k: dict(world_id=world, app_id=offset+i, title=names[i-1], response=r, screen=deepcopy(r))
              for i, (k, r) in enumerate(zip(keys, runs), 1)}
    return dict(source="synthetic", world_id=world, start_revision=40, apps=apps, services=probes,
                posts=posts, steps=asks, accounts=accounts, reads=reads, visible=deepcopy(reads),
                available_minutes={str(n+offset): 60 for n in range(1, 8)},
                new_app=dict(app_id=app, name="Рядом", owner_kind="resident", owner_id=1+offset, version=1,
                             status="live", capabilities=["publish"], price_minor=175),
                wallets=dict(before=[500, 100], paid=[325, 275], retry=[325, 275], reopened=[325, 275]),
                payouts_minor=[175], closed=closed, closed_reopened=deepcopy(closed))


def self_test(offset=0):
    fixture = exercise(offset)
    result = check(fixture)
    killed = {}
    def mutant(expected, alter):
        data = deepcopy(fixture)
        steps = {s["label"]: s for s in data["steps"]}
        alter(data, steps)
        try:
            check(data)
        except ValueError as err:
            require(str(err) == expected, f"{expected}: unexpected guard {err}")
            killed[expected] = True
        else:
            raise ValueError("survived: " + expected)

    mutant("post owner", lambda d, s: d["posts"]["public"].update(account_id=13+offset))
    mutant("double like", lambda d, s: d["reads"]["before"].update(likes=[1, 2, 1]))
    mutant("unknown comment", lambda d, s: s["reply"]["events"][0].update(parent_id=990))
    mutant("target ID", lambda d, s: s["comment"]["request"].update(target_id=2**53))
    mutant("world mismatch", lambda d, s: s["public"].update(event_world_id="other"))
    mutant("private share counted", lambda d, s: d["reads"]["before"].update(public_reposts=1))
    mutant("double payout", lambda d, s: d["wallets"].update(retry=[150, 450]))
    mutant("leaked body", lambda d, s: d["reads"]["revoked"].update(snippet=d["posts"]["limited"]["text"]))
    mutant("restricted post", lambda d, s: d["reads"]["before"]["recipient_posts"].append(102+offset))
    mutant("duplicate handle", lambda d, s: d["accounts"]["12"].update(handle=" @HERO1 "))
    mutant("wrong refusal", lambda d, s: s["closed_write"]["result"].update(reason="id_taken"))
    mutant("duplicate publication", lambda d, s: s["closed_write"]["request"].update(target_id=104+offset))
    mutant("forced adoption", lambda d, s: s["join"]["request"]["payload"].update(voluntary=False))
    mutant("negative visibility", lambda d, s: d["closed"].update(writable=None))
    mutant("omitted payment", lambda d, s: d.update(payouts_minor=[]))
    mutant("non-integer cost", lambda d, s: s["public"]["result"].update(cost_minutes=True))
    mutant("stale access", lambda d, s: d["visible"]["revoked_reopened"].update(old_notification={"text": "утечка"}))
    mutant("replayed payment", lambda d, s: s["retry_payment"].update(events=s["pay"]["events"]))
    mutant("time budget", lambda d, s: d["available_minutes"].update({str(1+offset): 59}))
    mutant("overlap across accounts", lambda d, s: s["cross"]["events"][0].update(at_minute=60))
    mutant("implicit second follow", lambda d, s: d["reads"]["before"]["first_only"].append([2+offset, 21+offset]))
    mutant("audience mismatch", lambda d, s: d["reads"]["before"].update(unique_known=7))
    mutant("closed product", lambda d, s: d["closed_reopened"].update(writable=True))
    mutant("restore mismatch", lambda d, s: d["reads"]["reopened"].update(public_posts=[]))
    mutant("catalog mismatch: x", lambda d, s: d["apps"][0].update(name="Twitter"))
    def identical(d, _):
        x = d["services"]["x"]["response"]
        for app in d["services"].values():
            app.update(screen=x, response=x)
    mutant("identical products", identical)
    def relabel(d, _):
        for i, app in enumerate(d["services"].values(), 1):
            app.update(screen={"title": app["title"], "ids": [i]}, response={"title": app["title"], "ids": [i]})
    mutant("identical mechanics", relabel)
    for key, error, change in (
        ("x", "Twitter alias", {"search": {"Twitter": [], "X": [1+offset]}}),
        ("x", "X quote", {"opened_author": 13}),
        ("threads", "Threads replies/audience", {"after_ig_follow": [2, 3]}),
        ("instagram", "Instagram expiry/access", {"at_1440": [210, 211, 212]}),
        ("tiktok", "TikTok feedback", {"skip": [4, 9]}),
        ("youtube", "YouTube archive/channel", {"short_channel": 52}),
        ("telegram", "Telegram role", {"channel_writers": [61, 63]}),
        ("discord", "Discord room", {"rooms_after_invite": [256, 257]}),
    ):
        def broken(d, _, key=key, change=change):
            for view in ("response", "screen"):
                d["services"][key][view].update(change)
        mutant(error, broken)
    return dict(synthetic_only=True, fixture=result, rejected=list(killed), n=len(killed))
