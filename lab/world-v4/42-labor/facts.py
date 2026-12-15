"""Evidence from native Studio, not outcomes of the hypothetical employment desk."""
from collections import Counter, defaultdict
from datetime import date, timedelta


def require(condition, why):
    if not condition:
        raise ValueError(why)


def role(p):
    """Distinct primary buckets. Overlays such as ownership are separate."""
    if p["employer"] is not None:
        return "named"
    if p["schedule"] == "freelance":
        return "self_proxy"
    if p.get("custom"):
        return "outside_proxy" if p["wage"] > 0 else "unknown"
    if p["title"] in {"entrepreneur", "freelancer"}:
        return "self_proxy"
    if p["title"] in {"student", "pensioner"}:
        return "transfer_status"
    if p["title"] == "unemployed":
        return "jobless_label"
    if p["title"] and p["wage"] > 0:
        return "outside_proxy"
    return "unknown"


def recent_seekers(x):
    today = date(2019, 1, 1) + timedelta(days=x["day"])
    return {rid for day, rid, action, *_ in x["audit"]["log"]
            if action == "search" and 0 <= (today - date.fromisoformat(day)).days < 28}


def facts(x):
    rows = x["audit"]["log"]
    staff = {int(i): f["id"] for f in x["firms"] for i in f["staff"]}
    require(len(staff) == sum(len(f["staff"]) for f in x["firms"]), "duplicate member")
    people = {r["id"]: r for r in x["residents"]}
    require({i: p["employer"] for i, p in people.items() if p["employer"] is not None}
            == staff, "unmatched employer")
    owners = {f["owner"] for f in x["firms"]}
    paid = defaultdict(int)
    months = defaultdict(list)
    reverse = defaultdict(list)
    kinds = Counter(row[2] for row in rows)
    for row in rows:
        day, who, event = row[:3]
        reverse[who].append(row)
        if event == "pay":
            paid[who] += row[4]
            months[who, day[:7]].append(row)
    require(all(p["net_wages"] == paid[i] for i, p in people.items()), "missing payroll")
    overlaps = [rs for rs in months.values() if len(rs) > 1]
    require(sum(len(rs) - 1 for rs in overlaps) == len(x["audit"]["repeat_month"]),
            "duplicate payment count")
    # Dates do not identify accrual periods. Retain both sources, not a netted total.
    switches = 0
    for pair in overlaps:
        if len(pair) == 2 and pair[0][3] is not None and pair[1][3] is None:
            history = reverse[pair[0][1]]
            middle = history[history.index(pair[0]) + 1:history.index(pair[1])]
            switches += any(e[2] in ("left", "laid_off") for e in middle)
    sums = Counter(role(p) for p in people.values())
    employed = {i for i, p in people.items() if role(p) in ("named", "outside_proxy")}
    orders = {r[1] for r in rows if r[2] == "order"}
    overtime = {r[1] for r in rows if r[2] == "overtime"}
    seekers = {r[1] for r in rows if r[2] == "search"}
    eligible = {i for i, p in people.items() if p["age"] >= 18 and p["available"]}
    statuses = {i for i, p in people.items() if role(p) in ("unknown", "jobless_label")}
    recent = recent_seekers(x)
    targets = sum(max(0, f["target"] - len(f["staff"])) for f in x["firms"])
    return dict(
        living=len(people), named=sums["named"], outside=sums["outside_proxy"],
        self_proxy=sums["self_proxy"], transfer=sums["transfer_status"],
        unemployed_label=sums["jobless_label"], unknown=sums["unknown"],
        owner=len(owners), owner_on_wage=len(owners & employed),
        overlap=len((owners | orders) & employed), side_order=len(orders & employed),
        order_paid_people=len(orders & people.keys()),
        overtime_people=len(overtime & people.keys()),
        overtime_minutes=sum(r[3] for r in rows if r[2] == "overtime"),
        overtime_net=sum(r[4] for r in rows if r[2] == "overtime"),
        searches=kinds["search"], eligible=len(eligible), no_search_observed=len(eligible - seekers),
        no_position_search_seen=len(eligible & statuses & seekers),
        no_position_no_search_seen=len((eligible & statuses) - seekers),
        shifts_start=sum(p["schedule"] == "shifts" for p in x.get("initial", [])),
        part_start=sum(p["schedule"] == "part_time" for p in x.get("initial", [])),
        applicants=len(seekers & eligible),
        potential_nonseekers=len(eligible - recent),
        no_position_recent=len(eligible & statuses & recent),
        no_position_no_recent=len((eligible & statuses) - recent),
        transfer_no_recent=len({i for i, p in people.items()
                                if role(p) == "transfer_status" and i not in recent | owners}),
        shifts=sum(p["schedule"] == "shifts" for p in people.values()),
        part_time=sum(p["schedule"] == "part_time" for p in people.values()),
        opened=kinds["found"], closed=kinds["closed"], active=len(x["firms"]),
        failed=sum(r[2] == "closed" and r[4] == "ran out of money" for r in rows),
        hired=kinds["hired"], left=kinds["left"], layoff=kinds["laid_off"],
        quit=kinds["quit"], places_to_target=targets,
        local=x["audit"]["inside"], external=x["audit"]["outside"],
        named_pay=sum(r[2] == "pay" and r[3] is not None for r in rows),
        external_pay=sum(r[2] == "pay" and r[3] is None for r in rows),
        two_sources=len(overlaps), overlap_switch=switches, events=x["audit"]["events"],
        with_local_shop=sum(any(f["city"] == p["city"] and f["products"]
                                for f in x["firms"]) for p in people.values()),
        cross_city=sum(people[int(i)]["city"] != f["city"]
                       for f in x["firms"] for i in f["staff"]),
        named_kop=sum(r[4] for r in rows if r[2] == "pay" and r[3] is not None),
        external_kop=sum(r[4] for r in rows if r[2] == "pay" and r[3] is None),
        routine_pairs=x.get("routine_pairs", 0), routine_local=x.get("routine_local", 0),
        residual_kop=x["audit"].get("rounding", 0),
        settlement_count=x["audit"].get("settlements", 0),
        negative_close=x["audit"].get("negative_close", 0),
        custom=sum(r["custom"] for r in people.values()),
    )

