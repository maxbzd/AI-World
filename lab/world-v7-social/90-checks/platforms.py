"""Check effects and returned IDs, not marketing strings or capability flags."""
from desktop import require
from journal import is_id, digest

NAMES = dict(x="X (Twitter)", threads="Threads", instagram="Instagram", tiktok="TikTok",
             youtube="YouTube", telegram="Telegram", discord="Discord")


def catalog(apps):
    require(len({a["app_id"] for a in apps}) == len(apps), "app ID")
    archive = [a for a in apps if a["service_key"] == "r6_history"]
    require(len(archive) <= 1 and all(a["capabilities"] == ["read_only"] for a in archive), "writeable R6 archive")
    apps = [a for a in apps if a not in archive]
    keys = {a["service_key"]: a for a in apps}
    require(len(keys) == len(apps) == len(NAMES) and set(keys) == set(NAMES), "service keys")
    ids = {key: app["app_id"] for key, app in keys.items()}
    require(all(map(is_id, ids.values())) and len(set(ids.values())) == len(ids), "app ID")
    for key, app in keys.items():
        require(app["name"] == NAMES[key] and app["status"] == "live" and app["owner_kind"] == "system"
                and app["capabilities"] and is_id(app["version"]), "catalog mismatch: " + key)
    return ids


def services(ids, probes, world):
    require(set(probes) == set(ids), "missing service")
    for key, app in ids.items():
        probe = probes[key]
        require(probe["world_id"] == world and probe["app_id"] == app, "wrong service context")
        # Distinguish swapping a label from a real feature: generic products with a union of
        # all capabilities also fail if their observed responses are interchangeable.
        require(probe["title"] == NAMES[key] and probe["screen"] == probe["response"], "service screen")
    require(len({digest(p["response"]) for p in probes.values()}) == 7, "identical products")
    require(len({frozenset(p["response"]) for p in probes.values()}) == 7, "identical mechanics")
    x, threads, ig, tik, yt, tg, ds = (probes[k]["response"] for k in NAMES)
    require(x["search"]["Twitter"] == x["search"]["X"] == [ids["x"]]
            and x["before"] == x["after"] and len(set(x["before"])) == len(x["before"]) > 0,
            "Twitter alias")
    original, quote = x["original"], x["quote"]
    require(quote["origin_post_id"] == original["post_id"] != quote["post_id"]
            and x["opened_author"] == original["account_id"] != quote["account_id"]
            and quote["replies"] and set(quote["replies"]).isdisjoint(original["replies"]), "X quote")
    require(threads["reply"]["parent_id"] == threads["question"]["comment_id"]
            and threads["reply"]["actor"] != threads["question"]["actor"]
            and threads["reply"]["actor"] in threads["question"]["contacts"]
            and threads["instagram_readers"] and threads["before"] == threads["after_ig_follow"]
            and threads["new_ig_reader"] in threads["instagram_readers"]
            and threads["new_ig_reader"] not in threads["after_ig_follow"], "Threads replies/audience")
    require(len(ig["album"]) > 1 and set(ig["album"]).issubset(ig["grid"]) and ig["reels"]
            and ig["story"] in ig["at_1439"] and ig["story"] not in ig["at_1440"]
            and set(ig["grid"]).issubset(set(ig["at_1439"]) & set(ig["at_1440"]))
            and ig["allowed"] and not ig["after_revoke"], "Instagram expiry/access")
    require(tik["creator"] not in tik["follows"] and tik["clip"] in tik["by_interest"]
            and tik["response_origin"] == tik["clip"] != tik["response_clip"]
            and len({tuple(tik[arm]) for arm in ("skip", "complete", "respond")}) == 3
            and all(tik[arm] for arm in ("skip", "complete", "respond")), "TikTok feedback")
    require(yt["short_channel"] == yt["long_channel"] and is_id(yt["long_channel"])
            and yt["archive"] in yt["search_hits"] and yt["archive"] not in yt["recent"]
            and yt["archive"] in yt["playlist"] and yt["replay_of"] == yt["live_id"]
            and is_id(yt["live_id"]), "YouTube archive/channel")
    require(tg["recipient"] in tg["private_chat"] and tg["recipient"] in tg["discussion_members"]
            and tg["recipient"] in tg["subscribers"] and tg["recipient"] not in tg["channel_writers"]
            and tg["author"] in tg["channel_writers"] and tg["forward_link"]
            and not tg["after_revoke"] and not tg["unauthorized_publish_events"], "Telegram role")
    require(ds["invitee"] in ds["server_members"] and ds["open_room"] in ds["rooms_after_invite"]
            and ds["locked_room"] not in ds["rooms_after_invite"]
            and ds["locked_room"] in ds["rooms_after_role"] and ds["invitee"] in ds["voice_participants"]
            and len(set(ds["voice_participants"])) >= 2 and ds["voice_end"] > ds["voice_start"], "Discord room")
    return list(NAMES)


def check_81(o):
    """Optional read-only compatibility check on social81's native contract.json, not play."""
    ids = catalog(o["apps"])
    view, approved, hidden = o["public"], o["approved"], o["locked"]
    require(view["account"]["app_id"] == ids["x"] and hidden["account"]["app_id"] == ids["threads"]
            and view["account"]["handle"] == hidden["account"]["handle"]
            and view["account"]["account_id"] != hidden["account"]["account_id"], "81 accounts")
    require((o["audience"]["links"], o["audience"]["unique_known"]) == (7, 5)
            and o["audience"]["unique_total"] is None and view["counters"]["followers_known"] == 3
            and "counters" not in hidden and not hidden["posts"], "81 audience")
    require([p["post_id"] for p in view["posts"]] == [101]
            and sorted(p["post_id"] for p in approved["posts"]) == [101, 102], "81 readers")
    revoked = o["after_revocation"]
    require(revoked["link"] is None and revoked["audience"]["links"] == 6
            and revoked["audience"]["unique_known"] == 4 and o["reopened_revision"] == view["revision"],
            "81 revoked and reopened")
    req, receipt = o["follow"]["request"], o["follow"]["receipt"]
    ev, = [a for a in o["confirmed_actions"] if a["kind"] == "follow"]
    require(req["world_id"] == o["world_id"] and receipt["accepted"] is True
            and receipt["event_ids"] == [ev["event_id"]] and ev["app_id"] == ids["x"]
            and all(req[k] == ev[k] for k in ("actor_account_id", "target_kind", "target_id", "kind")),
            "81 action linkage")
    return dict(native="81", world=o["world_id"], names=len(ids), follow_event=ev["event_id"],
                before=o["audience"], after=revoked["audience"], ignored="fixture_83_89")


def check_84(o):
    """Optional: verify only the part present in the isolated formats export."""
    rows = {r["app"]: r for r in o["rows"]}
    require(set(rows) == set(NAMES.values()) and len(rows) == len(o["rows"]), "84 service names")
    primary = ("short_text", "thread", "photo", "short_video", "long_video", "channel", "short_text")
    require(tuple(rows[name]["format"] for name in NAMES.values()) == primary, "84 swapped format")
    require(rows["Discord"]["visible"] == "group" and not rows["Discord"]["search"], "84 hidden group")
    mechanics = {(r["format"], r["price"]["prepare"], r["price"]["read"], r["visible"],
                  r["search"], r["repost"], r["ttl"]) for r in rows.values()}
    require(len(mechanics) == 7, "84 duplicate product")
    events = o["chain"]
    require(len({e[0] for e in events}) == len(events), "84 duplicate action")
    for r in rows.values():
        publish, = [e for e in events if e[3] == "publish" and e[5] == r["post_id"]]
        require(r["price"]["read"] >= 0 and publish[6] == r["price"]["prepare"] > 0, "84 publication cost")
    return dict(native="84", names=len(rows), different_formats_and_costs=len(mechanics), events=len(events))
