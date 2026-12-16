"""Independent, read-only checks against the actual R6 SQLite event log."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import sqlite3


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate_cache(records):
    # Brain::create_character always journals portraits, even for non-cacheable MockMind.
    check(list(records) == [("character", "mock-v1", 13)], "unexpected model/call provenance")


def read(db):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        validate_cache(con.execute("select kind, model, count(*) from llm_calls group by kind, model"))
        rows = con.execute("select seq,t,payload from events order by seq").fetchall()
        check([x[0] for x in rows] == list(range(1, len(rows)+1)), "sequence gap")
        return rows


def fingerprint(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def deltas(effects, who, tag):
    return [delta for actor, delta in effects if actor == who and delta["type"] == tag]


def one(values):
    check(len(values) == 1, f"expected one record, got {len(values)}")
    return values[0]


def money(effects, who):
    return sum(x["amount"] for x in deltas(effects, who, "cash"))


def parse(row):
    seq, at, payload = row
    e = json.loads(payload)
    who = e.get("id")
    if e["type"] == "action_resolved":
        a = one(e["actions"])
        check(a["ok"], "unsuccessful action")
        p = a["primitive"]
        if p["kind"] in ("initiative", "discovery"):
            p = p["action"]
        return seq, at, who, p.get("op", p.get("kind")), a["effects"], a["minutes"]
    if e["type"] == "effects":
        p = one(deltas(e["effects"], who, "pilot"))
        return seq, at, who, p["record"]["op"], e["effects"], 0
    return seq, at, who, e["type"], [], 0


def portrait_skill(base, payload):
    # Optional initial_skill is normally absent, not a JSON null.
    check(payload.get("initial_skill") is None, "unexpected initial skill")
    return max(base, .6 * payload["portrait"]["mind"]["intelligence"])


def request_check(method, titles):
    check(all(title.casefold() not in method.casefold() for title in titles),
          "answer already present in original request")


def paper_history(menu, rows):
    docs = [{"firm": i, "id": i+6, "steps": [], "reviews": [], "cost": 0, "minutes": 0}
            for i in (1, 2)]
    requests, budget, base, methods = {}, {}, {}, []
    check(json.loads(rows[0][2])["seed"] == menu["seed"], "wrong world")
    for row in rows:
        seq, at, who, op, fx, minutes = parse(row)
        if op == "born":
            birth = json.loads(row[2])
            check(not birth["real"], "non-synthetic data")
            budget[who] = birth["cash_minor"]
            base[who] = birth["skill"]
        elif op == "portrait":
            portrait = json.loads(row[2])
            base[who] = portrait_skill(base[who], portrait)
        elif op in {"work", "propose", "publish"}:
            record = one(deltas(fx, who, "initiative"))["record"]["Save"]
            card = record["card"]
            check(card["owner"] == who and card["need"] == menu["need"], "wrong need")
            if card["track"] == "civic":
                check(op == "propose" and card["id"] == who-6 and who not in requests,
                      "task assigned after proposal")
                requests[who] = (seq, card["field"])
                methods.append(card["method"])
                continue
            doc = docs[who-1]
            check(card["track"] == "research" and card["id"] == doc["id"], "not research")
            doc["cost"] -= money(fx, who)
            doc["minutes"] += minutes
            if op == "propose":
                check(len(requests) == 6, "need must precede hypothesis")
                doc.update(propose=seq, field=card["field"], title=card["title"])
            elif op == "work":
                step = record["step"]
                check(step["who"] == who and step["cost_minor"] == -money(fx, who)
                      and minutes == 120, "work accounting")
                doc["steps"].append([seq, step["passed"]])
            else:
                check(card["stage"] == "published" and card["fee_uah"] == 0
                      and sum(step[1] for step in doc["steps"]) == 3, "premature publication")
                doc["published"] = seq
        elif op in {"register", "review"}:
            event = one(deltas(fx, who, "discovery"))["event"]
            check((event["at"], event["who"]) == (at, who), "wrong reviewer")
            if op == "register":
                registered = event["change"]["registered"]
                paper = registered["paper"]
                doc = docs[who-1]
                check(paper["id"] == doc["id"] and paper["owner"] == who and not
                      (paper["partner"] or paper["sources"] or paper["origin"] or paper["opposes"])
                      and doc["published"] < seq and (money(fx, who), minutes) == (-2000, 30),
                      "bad provenance")
                doc.update(registered=seq, sound=registered["sound"])
                doc["cost"] += 2000
                doc["minutes"] += 30
            else:
                rev = event["change"]["reviewed"]
                doc = docs[rev["id"]-7]
                check(doc["id"] == rev["id"] and doc["registered"] < seq
                      and rev["method"] == "replicate" and (money(fx, who), minutes) == (-12000, 120),
                      "not a paid independent replication")
                doc["reviews"].append([seq, who, rev["result"]])
        elif op == "launch":
            p = one(deltas(fx, who, "pilot"))
            doc = docs[who-1]
            terms = p["record"]["terms"]
            offer = menu["offers"][who-1]
            till = one(deltas(fx, who, "business_cash"))
            check(p["business"] == who and terms == offer["terms"] and terms["idea"] == doc["id"]
                  and (till["id"], till["amount"]) == (who, -terms["setup_minor"]), "wrong startup")
            doc.update(workshop=seq, status=offer["status"], setup=terms["setup_minor"])
    for method in methods:
        request_check(method, [d["title"] for d in docs])
    for doc, offer in zip(docs, menu["offers"], strict=True):
        if offer is None:
            check("published" not in doc and len(doc["steps"]) == 9, "unexplained missing offer")
            continue
        verify_review(doc)
    for p in menu["people"]:
        who = p["who"]
        check((requests[who][1], budget[who]) == (p["goal"], p["budget"]), "changed goal/budget")
        p.update(request=requests[who][0], base=base[who])
    return docs


def verify_review(doc):
    reviewers = {who for seq, who, _ in doc["reviews"]
                 if doc["registered"] < seq < doc["workshop"]}
    check(len(doc["reviews"]) == len(reviewers) == 2 and reviewers <= {3, 4, 5, 6},
          "non-independent review")
    votes = Counter(r[2] for r in doc["reviews"])
    status = ("confirmed" if votes["supports"] == 2 else "refuted" if votes["contradicts"] == 2
              else "disputed" if votes["contradicts"] else "unverified")
    check(status == doc["status"], "unsupported verdict")


def apply_skill(fx, who, at, target, activity, person, level):
    """Check session and reconstruct life::effective from the journal independently."""
    sessions = [d["record"] for d in deltas(fx, who, "life") if d["record"]["change"] == "session"]
    session = one(sessions)
    entry = session["entry"]
    check((entry["subject"], entry["activity"], entry["at"], entry["minutes"])
          == (target, activity, at, 60), "wrong application or lesson")
    if target == person["goal"]:
        skill = session["skill"]
        t, p, e = map(skill.get, ("theory", "practice", "error"))
        part = min(100, max(0, .76*p + .24*min(t, 15+1.3*p) - e))
        b = person["base"]
        level = min(100, max(0, b+(100-b)*part/125-.7*e))
    return level, entry["change"]


def purchase(fx, who, bid, offer):
    price = bid["price_minor"]
    check(money(fx, who) == -price and price > 0, "missing charge")
    if bid["op"] == "sale":
        t = offer["terms"]
        check(all(t[k] == bid[k] for k in ("price_minor", "commission_minor", "tax_minor")),
              "price or charges changed")
        till = one(deltas(fx, who, "business_cash"))
        check(till["amount"] + t["commission_minor"] + t["tax_minor"] == price
              and till["id"] == t["owner"], "wrong workshop balance")
    else:
        q = offer["quotes"][0]
        check((bid["seller"], price) == (q["seller"], q["price_minor"])
              and price == min(item["price_minor"] for item in offer["quotes"]), "not cheapest")
        if q["seller"]["kind"] == "product":
            sale = one(deltas(fx, who, "sale"))
            check(sale["amount_minor"] == price and sale["business"] == q["seller"]["business"],
                  "wrong tutor balance")
    return price



def events(menu, plan, summary, rows):
    arm = summary["arm"]
    people = menu["people"]
    answers = []
    for person, slot in zip(people, plan, strict=True):
        firm = None if slot < 0 else slot//3+1
        if arm == "U":
            firm = next((i for i, x in enumerate(menu["offers"], 1)
                         if x and x["skill"] == person["goal"]), None)
        answers.append(dict(who=person["who"], firm=firm, level=person["base"], charge=0,
                            matched=bool(firm and menu["offers"][firm-1]["skill"] == person["goal"])))
    stopped = {}
    for row in rows:
        seq, at, who, op, fx, minutes = parse(row)
        if op == "stop":
            trial = one(deltas(fx, who, "pilot"))
            check(who not in stopped and who == trial["business"] and money(fx, who) == 0,
                  "wrong stop")
            stopped[who] = seq
            continue
        check(7 <= who <= 12, "non-customer")
        i = who-7
        person, ans = people[i], answers[i]
        expected, level = ans["firm"], ans["level"]
        if op in ("sale", "other", "refuse"):
            check(at == menu["at"] and "response" not in ans, "repeated response")
            pilot = one(deltas(fx, who, "pilot"))
            firm = pilot["business"]
            check(firm not in stopped, "response after stop")
            offer, bid = menu["offers"][firm-1], pilot["record"]
            ans.update(response=seq, reply=op, addressed=firm)
            if op == "refuse":
                check(money(fx, who) == 0 and not deltas(fx, who, "life"), "charged on refusal")
            else:
                check(expected == firm and (op == "other") == (arm == "T"), "wrong purchase")
                price = purchase(fx, who, bid, offer)
                check(price <= person["budget"], "over budget")
                skill, activity = (offer["skill"], "course") if op == "sale" else ("learning", "mentor")
                level, effect = apply_skill(fx, who, at, skill, activity, person, level)
                ans.update(charge=price, lesson=effect)
            ans["paid"] = level
        elif op == "adopt":
            check(expected and "adopted" not in ans and at-menu["at"] == 1440
                  and minutes == 60 and money(fx, who) == 0, "adopt not separate")
            record = one(deltas(fx, who, "initiative"))["record"]
            check(record["Use"]["id"] == expected+6, "wrong publication")
            skill = menu["offers"][expected-1]["skill"]
            level, effect = apply_skill(fx, who, at, skill, "experience", person, level)
            ans.update(adopted=level, application=effect, adopt=seq)
        else:
            check(op == "work" and "work" not in ans and minutes == 60 and money(fx, who) == 0
                  and at-menu["at"] == 2880, "missing independent work")
            record = one(deltas(fx, who, "initiative"))["record"]["Save"]
            c, step = record["card"], record["step"]
            check(c["owner"] == who and c["id"] == who-6 and c["field"] == person["goal"]
                  and c["attempts"] == 1 and step["who"] == who, "wrong project")
            level, effect = apply_skill(fx, who, at, person["goal"], "experience", person, level)
            ans.update(work=seq, passed=step["passed"], step=effect)
        ans["level"] = level
    for i, ans in enumerate(answers):
        check("passed" in ans and bool(ans["firm"]) == ("adopted" in ans), "incomplete outcome")
        if ans["firm"] and arm != "U":
            reply = "other" if arm == "T" else "refuse" if arm in "FP" else "sale"
            if arm == "T" and menu["offers"][ans["firm"]-1]["quotes"][0]["price_minor"] > people[i]["budget"]:
                reply = "refuse"
            check(ans["reply"] == reply and ans["response"] < ans["adopt"] < ans["work"],
                  "wrong response chronology")
        actual = [summary[k][i] for k in ("before", "paid", "adopted", "end")]
        before = people[i]["base"]
        independent = [before, ans.get("paid", before), ans.get("adopted", before), ans["level"]]
        check(all(math.isclose(x, y, abs_tol=.00003) for x, y in zip(actual, independent, strict=True)),
              f"skill replay {independent} != {actual}")
        del ans["level"]
        ans.update(before=actual[0], paid=actual[1], adopted=actual[2], end=actual[3],
                   gain=round(actual[3]-actual[0], 8),
                   minutes=60+60*bool(ans["firm"])+60*bool(ans["charge"]))
    check(sorted(stopped) == summary["stopped"], "missing stop")
    for firm in (1, 2):
        if menu["offers"][firm-1] is None:
            continue
        sold = [x for x in answers if x.get("reply") == "sale" and x["firm"] == firm]
        adverse = menu["offers"][firm-1]["status"] in {"disputed", "refuted"}
        positive = any(x["passed"] and x["adopted"] > x["paid"] for x in sold)
        check(len(sold) <= 3 and (firm in stopped) == (len(sold) < 3 and
              (not sold and adverse or bool(sold) and not positive)), "capacity/stop")
    return answers, stopped


def sources(doc, answers, stopped):
    if "published" not in doc:
        return {}
    firm = doc["firm"]
    facts = {doc[k]: k for k in ("published", "registered", "workshop")}
    facts.update({r[0]: "reviewed" for r in doc["reviews"]})
    for ans in answers:
        if ans["firm"] == firm:
            facts[ans["adopt"]] = "adopted"
            if ans.get("reply") == "sale":
                facts[ans["response"]] = "ticket"
    if firm in stopped:
        facts[stopped[firm]] = "stopped"
    return facts


def digest_sources(cards, docs, answers, stopped):
    check("sound" not in json.dumps(cards), "latent information escaped")
    found = 0
    for doc in docs:
        facts = sources(doc, answers, stopped)
        if not facts:
            continue
        card = one([c for c in cards if c["kind"] == "idea" and c["id"] == doc["id"]])
        actual = {int(s["seq"]): s["fact"] for s in card["sources"]}
        check(len(actual) == len(card["sources"]) and actual == facts, "wrong #46 evidence")
        n = Counter(facts.values())
        check((card["adopters"], card["attendees"]) == (n["adopted"], n["ticket"]),
              "purchase conflated with adoption")
        check((card["skill"] is None) == (n["adopted"] < 3), "small-group skill disclosure")
        if n["adopted"] >= 3:
            changes = [a["application"] for a in answers if a["firm"] == doc["firm"]]
            check(card["skill"] == {"measured": len(changes), "up": sum(x > 0 for x in changes),
                                    "down": sum(x < 0 for x in changes)}, "wrong #46 measurement")
        found += len(actual)
    return found


def parity(d, m):
    check([x["who"] for x in d] == [x["who"] for x in m], "order")
    check([bool(x["charge"]) for x in d] == [bool(x["charge"]) for x in m]
          and Counter(x["firm"] for x in d) == Counter(x["firm"] for x in m)
          and sum(x["charge"] for x in d) == sum(x["charge"] for x in m)
          and [x["minutes"] for x in d] == [x["minutes"] for x in m], "unfair comparison")


def inspect_world(folder, topic, menu, plans, results, digest):
    root = read(folder / "root.db")
    check(len(results) == len(plans) and {r["arm"] for r in results} == set(plans), "missing trial")
    docs = paper_history(menu, root)
    outcomes, extra = {}, None
    for summary in results:
        arm = summary["arm"]
        rows = read(folder / f"{arm}.db")
        check(rows[:len(root)] == root, "changed prehistory")
        answers, stopped = events(menu, plans[arm], summary, rows[len(root):])
        links = digest_sources(summary["cards"], docs, answers, stopped) if digest else None
        if "followup" in summary:
            extra = summary["followup"]
            extended = read(folder/"continuation.db")
            check(arm == "D" and extended[:len(rows)] == rows, "changed owner history")
            followup(answers, extra, extended[len(rows):])
        outcomes[arm] = dict(seats=plans[arm], people=answers, stops=stopped, links=links,
                             cards=summary["cards"], end=summary["digest"],
                             events=len(rows), hash=fingerprint(rows))
    parity(outcomes["D"]["people"], outcomes["M"]["people"])
    return dict(seed=menu["seed"], topic=topic, menu=menu, papers=docs,
                prefix=fingerprint(root), outcomes=outcomes, followup=extra)


def followup(answers, extra, tail):
    buyers = [a for a in answers if a["firm"]]
    choices = extra["choices"]
    check(len(choices) == len(buyers) and len(tail) == len(choices)+extra["new_events"]
          and extra["new_events"] > 0, "missing decisions")
    for a, choice, row in zip(buyers, choices, tail[:len(choices)], strict=True):
        seq, _, who, op, fx, minutes = parse(row)
        card = one(deltas(fx, who, "initiative"))["record"]["Save"]["card"]
        keep = a["passed"] and a["adopted"] > a["paid"]
        check(who == a["who"] == choice["who"] and op == "propose" and minutes == 30
              and card["id"] == choice["new"] and choice["linked"] == keep
              and choice["from"] == a["firm"]+6
              and card["parent"] == (choice["from"] if keep else None), "wrong reuse decision")
        choice["seq"] = seq
