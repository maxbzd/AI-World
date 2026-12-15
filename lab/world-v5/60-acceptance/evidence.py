"""Assertions operate on structured observations instead of screenshot similarity."""
from contextlib import contextmanager
from datetime import date, timedelta
import json
from time import perf_counter

from desktop import cents, check, hash_of

PASS, FAIL, ABSENT, SKIP = "пройдено", "ошибка", "отсутствует", "не запускалось"


class Record:
    def __init__(self, out):
        self.out = out
        self.results = {"steps": [], "worlds": []}

    def flush(self):
        (self.out / "result.json").write_text(
            json.dumps(self.results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @contextmanager
    def step(self, name):
        start = perf_counter()
        data = {"name": name, "status": FAIL}
        self.results["steps"].append(data)
        try:
            yield data
        except Exception as exc:
            data["error"] = f"{type(exc).__name__}: {str(exc)[:350]}"
            raise
        else:
            data["status"] = PASS
        finally:
            data["ms"] = round((perf_counter() - start) * 1000, 2)
            self.flush()
            print(name, data["status"], data.get("error", ""), flush=True)

    def verdict(self, name, condition, **evidence):
        try:
            with self.step(name) as step:
                step.update(evidence)
                check(condition, name)
        except AssertionError:
            pass  # Preserve the red row; keep testing independent properties.

    def missing(self, name, reason, status=ABSENT):
        check(status in (ABSENT, SKIP), "invalid missing status")
        self.results["steps"].append(dict(name=name, status=status, reason=reason))
        self.flush()


def delta(before, after):
    return {k: [before.get(k), after.get(k)] for k in sorted(before.keys() | after.keys())
            if k not in before or k not in after or before[k] != after[k]}


def payroll(rows, hero):
    paid = []
    for seq, t, kind, subject, raw in rows:
        if kind == "payday" and subject == hero:
            payload = json.loads(raw)
            check(payload["id"] == hero, "payday subject")
            paid.append([seq, t, "outside", payload["amount_minor"]])
        elif kind == "business_monthly":
            payload = json.loads(raw)
            for who, amount in payload["wages"]:
                if who == hero:
                    paid.append([seq, t, payload["id"], amount])
    return paid


def activity(rows, hero):
    # Ignore the player's intervention, text of a thought and shifted seq numbers.
    decisions = []
    for _, t, kind, subject, raw in rows:
        if kind == "action_resolved" and subject == hero:
            for a in json.loads(raw)["actions"]:
                decisions.append([t, a["primitive"]["kind"], a["ok"], a["minutes"]])
    return decisions


def observe(client, key, hero=1):
    w = client.world()
    r = next(x for x in w["residents"] if x["id"] == hero)
    d = client.resident(hero)
    check(d["id"] == hero and d["name"] == r["name"], "wrong dossier")
    for attr in ("profession", "occupation", "employer", "wage_uah"):
        check(d["work"][attr] == r[attr], f"world vs dossier: {attr}")
    check(d["finance"]["cash_uah"] == r["cash_uah"], "cash disagreement")
    firms = [b["id"] for b in w["businesses"] if hero in b["employees"]]
    check(firms == ([r["employer"]["id"]] if r["employer"] else []),
          "employment does not match company roster")
    rows = client.events(key)
    check(rows and all(n == row[0] for n, row in enumerate(rows, 1)), "journal gap")
    check(len(rows) == client.call("/api/events?limit=1")["head_seq"], "journal head")
    pay = payroll(rows, hero)
    earned = cents(d["finance"]["earned_wages_uah"])
    check(earned == sum(row[-1] for row in pay), "payroll vs accumulated wages")
    check(client.query(key, "SELECT COUNT(*) FROM llm_calls") == [(0,)], "model request")
    return {
        "hero": hero, "name": r["name"], "age": r["age"], "city": r["city"],
        "job": r["profession"], "occupation": r["occupation"], "firms": firms,
        "wage": cents(r["wage_uah"]), "cash": cents(r["cash_uah"]), "earned": earned,
        "partner": (d["love"]["partner"] or {}).get("id"), "family": hash_of(d["family"]),
        "ties": hash_of(r["relations"]), "since": d["education"]["job_since"],
        "others": hash_of([x for x in w["residents"] if x["id"] != hero]),
        "personal": hash_of({k: r[k] for k in
                             ("alive", "sex", "district", "citizenship", "lifestyle", "body",
                              "traits", "skill", "followers", "following", "owns_businesses")}),
        "time": w["now_minutes"], "digest": w["digest"], "events": len(rows),
        "log": hash_of(rows),
    }


def retry_safe(first_body, second_body, status, committed, final):
    # A successful idempotent acknowledgement or a stale-revision conflict
    # can both be safe. No second event is expected in either case.
    return first_body == second_body and status in (200, 409) and committed == final


def exact_edit(before, after, wage):
    allowed = {"events", "digest", "log", "wage"}
    return (after["wage"] == wage and after["events"] == before["events"] + 1
            and not (set(delta(before, after)) - allowed))


def single_record(rows, previous, hero, op=None):
    check(len(rows) == previous + 1, "expected a single committed record")
    seq, _, kind, _, payload = rows[-1]
    change = json.loads(payload)
    check(seq == previous + 1 and kind == change["type"] == "god"
          and change["targets"] == [hero] and len(change["ops"]) == 1, "wrong edit target")
    if op is not None:
        check(change["ops"] == [op], "different operation in journal")
    return change["ops"][0]


def unique_payments(pay):
    # A second payer within 31 days is not automatically a bug (job transition).
    return len({(t, payer) for _, t, payer, _ in pay}) == len(pay)


def compare(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return dict(index=i, left=x, right=y)
    if len(a) != len(b):
        i = min(len(a), len(b))
        return dict(index=i, left=a[i:i+1], right=b[i:i+1])
    return None


def news_sources(feed, rows):
    check(feed and len({x["id"] for x in feed}) == len(feed), "empty or duplicate news")
    matched, other = [], []
    for item in feed:
        seq = int(item["id"].split("-")[0])
        # R6 also publishes external calendar events and exchange quotes; their
        # synthetic IDs (core/src/news.rs) are NOT references to journal rows.
        lo = (2**63 - 1) // 4
        if ((item["kind"] == "world" and lo <= seq < 2*lo) or
                (item["kind"] == "market" and seq >= (2**63 - 1) // 2)):
            other.append(item["id"])
            continue
        check(0 < seq <= len(rows) and rows[seq-1][0] == seq, "news has no source")
        when = date(2019, 1, 1) + timedelta(days=rows[seq-1][1] // 1440)
        check(when.isoformat() == item["date"], "news dated differently from source")
        matched.append(seq)
    return matched, other


def exit_code(summary):
    if summary.get(FAIL):
        return 1
    return 0 if set(summary) == {PASS} and summary[PASS] > 0 else 2
