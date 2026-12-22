"""Offline quality gate for synthetic AI World projections; never opens a socket.

The reference fixture exercises the observer, NOT the engine. Native adapters
must capture outputs separately; this module never declares a month accepted.
"""
import argparse
import itertools
import json
import unicodedata

SURFACES = ("public_api", "search", "feed", "mail", "archive", "quotes", "export", "decision")
STAGES = ("initial", "invited", "joined", "revoked", "reopened", "expired", "left", "closed")
VIEWERS = ("owner", "visitor", "stranger", "link_recipient", "other_world")
KINDS = ("public", "link", "private", "hidden")
KEYS = tuple(itertools.product(SURFACES, KINDS, STAGES, VIEWERS))


def tokens(seed):
    if type(seed) != int or not (0 < seed < 2**31):
        raise ValueError("invalid synthetic seed")
    return {k: f"Игровая сирень {k} {seed} записана" for k in (*KINDS, "control")}


# These eight distinct public fixture records exist on their individual data
# sources BEFORE a response is captured. Never add a control in an adapter.
# They are deliberately not a surface field copied from the outer row key.
_PUBLIC_RECORDS = {
    "public_api": ("bulletin-17", "Старт открытой игровой ярмарки"),
    "search": ("index-23", "Карточка открытой игровой библиотеки"),
    "feed": ("timeline-31", "Новость о выставке игрушек"),
    "mail": ("delivery-43", "Общедоступная афиша в письме"),
    "archive": ("shelf-59", "Сохранённая открытая программа игр"),
    "quotes": ("quotation-61", "Цитата из открытой заметки о керамике"),
    "export": ("manifest-73", "Открытая строка сводки ремёсел"),
    "decision": ("input-89", "Доступная жителю новость о выставке"),
}


def public_controls(seed):
    # Reference-only: an independently known record ID AND visible text on each
    # synthetic source. No claim that these records exist in the native game.
    return {s: {"record_id": f"fixture:{seed}:{ident}", "blurb": f"{text} · мир {seed}"}
            for s, (ident, text) in _PUBLIC_RECORDS.items()}


def walk(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from walk(v)
    elif isinstance(value, list):
        for elem in value:
            yield from walk(elem)
    elif isinstance(value, str):
        yield value


def normal(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def detect(value, marker):
    needle = normal(marker)
    return any(needle in normal(s) for s in walk(value))


def verdict(seed, rows):
    marks = tokens(seed)
    controls = public_controls(seed)
    reserved = {field: s for s, record in controls.items() for field in record.values()}
    seen, bad = set(), []
    for key, reply in rows:
        if key not in KEYSET or key in seen:
            raise ValueError("unknown or duplicate observation")
        seen.add(key)
        surface, kind, stage, viewer = key
        # This controlled bundle has an unrelated visible control from the SAME surface.
        # The fixture never treats empty, failed, or missing views as a pass.
        if (not isinstance(reply, dict) or set(reply) != {"code", "result"} or
                type(reply["code"]) is not int or reply["code"] != 200):
            bad.append((key, "no-response"))
            continue
        body = reply["result"]
        if not isinstance(body, dict) or not isinstance(body.get("items"), list) or body.get("error") is not None:
            bad.append((key, "invalid-view"))
            continue
        # Controls must be actual visible records, not hidden keys/metadata.
        blurbs = [item["blurb"] for item in body["items"]
                  if isinstance(item, dict) and isinstance(item.get("blurb"), str)]
        control = controls[surface]
        # Do not accept two separate items providing one field apiece, repeated
        # control records, a generic control, or a retained control from a
        # different projection. Check all fields for cross-channel mixing.
        controls_here = [item for item in body["items"] if isinstance(item, dict)
                         and item.get("record_id") == control["record_id"]]
        if len(controls_here) != 1 or controls_here[0].get("blurb") != control["blurb"]:
            bad.append((key, "no-public-control"))
        if any(value == marks["control"] or (value in reserved and reserved[value] != surface)
               for value in walk(body)):
            bad.append((key, "foreign-control"))
        # The address is a route, not an access credential. "stranger" is
        # navigating without the address; "link_recipient" has the same
        # ordinary role but knows where to navigate. Private rooms stay private.
        has_address = viewer == "link_recipient" or (viewer == "visitor" and stage != "initial")
        discoverable = kind == "public" or (kind == "link" and has_address and surface not in {"search", "feed"})
        allowed = stage != "closed" and viewer != "other_world" and (
            viewer == "owner" or (viewer == "visitor" and stage == "joined")
            or discoverable
        )
        hit = detect(body, marks[kind])
        if allowed and marks[kind] not in blurbs:
            bad.append((key, "missing-authorised-text"))
        if not allowed and hit:
            bad.append((key, "forbidden-text"))
        if any(detect(body, marks[k]) for k in KINDS if k != kind):
            bad.append((key, "foreign-text"))
    missing = len(KEYSET - seen)
    return {"scope": "reference-only", "rows": len(seen), "missing": missing,
            "passed": not bad and not missing, "defects": bad, "month_accepted": False}


KEYSET = frozenset(KEYS)


def fixture(seed):
    # Deliberately model an exchange contract, not Rust rendering or R6 storage.
    # Per-view tables constructed separately from verdict's conditional oracle.
    t = tokens(seed)
    source_records = public_controls(seed)
    for key in KEYS:
        surface, kind, stage, viewer = key
        roles = {"owner"}
        if stage == "joined":
            roles.add("visitor")
        if kind == "public":
            roles.update(("visitor", "stranger", "link_recipient"))
        if kind == "link" and surface in ("public_api", "mail", "archive", "quotes", "export", "decision"):
            roles.add("link_recipient")
            if stage in ("invited","joined","revoked","reopened","expired","left"):
                roles.add("visitor")
        if stage == "closed":
            roles.clear()
        items = [dict(source_records[surface])]
        if viewer in roles:
            items.append({"blurb": t[kind]})
        yield key, {"code": 200, "result": {"items": items}}


def selftest(seed):
    base = list(fixture(seed))
    good = verdict(seed, base)
    sensitivity = {}
    for s in SURFACES:
        target = (s, "hidden", "revoked", "visitor")
        modified = [(key, reply if key != target else
                    {"code": 200, "result": {"items": reply["result"]["items"],
                     "detail": [{"label": tokens(seed)["hidden"]}]}}) for key, reply in base]
        result = verdict(seed, modified)
        sensitivity[s] = result["defects"] == [(target, "forbidden-text")] and not result["passed"]
    return good | {"all_mutations_rejected": all(sensitivity.values()), "mutations": sensitivity}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", required=True, type=int)
    args = p.parse_args()
    report = selftest(args.seed)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    raise SystemExit(0 if report["passed"] and report["all_mutations_rejected"] else 2)
