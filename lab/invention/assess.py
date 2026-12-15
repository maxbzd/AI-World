"""№18: paired analysis of synthetic worlds only; never reads player saves."""
import argparse
import csv
import hashlib
import json
import os
import random
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["AUDIT_ROOT"] = str(ROOT)
sys.path.insert(0, str(ROOT / "lab/idea_diversity"))
import compare as old
import compare_v2 as b2

ARMS = ("A", "B2", "C")
check = old.check
CITIES = {x["problem"]: x for f in ["initiative-needs", "initiative-needs-atlas"]
          for x in map(json.loads, (ROOT / f"data/{f}/needs.jsonl").read_text(encoding="utf8").splitlines())}
EXTRA = {}
for line in (ROOT / "core/src/initiatives/pilots.txt").read_text(encoding="utf8").splitlines():
    if not line.startswith("#"):
        key, family, field, label, step, stop = line.split("|")
        EXTRA[key, step] = (family, field, label, stop)
CHANGES = {**b2.REFINED, **EXTRA}


def sample_units():
    root = ROOT / "core/src/initiatives"
    problems = dict(re.findall(r'Problem \{\s+name: "([^"]+)",\s+need: "([^"]+)"',
                               (root / "ideas.rs").read_text(encoding="utf8")))
    by_id = {n["id"]: n["problem"] for n in CITIES.values()}
    units = {}
    for name, keys in (("samples.txt", by_id), ("briefs.txt", problems)):
        for line in (root / name).read_text(encoding="utf8").splitlines():
            if line and not line.startswith("#"):
                fields = line.split("|")
                units[keys[fields[0]]] = fields[-1]
    check(len(units) == 127, "sample coverage")
    return units


UNITS = sample_units()


def verify_probe(p):
    check(f": {UNITS[p['need']]}. Стоп: " in p["method"] and " · " in p["title"],
          "wrong pilot unit: check for an old binary or mixed replay")
    intervene(p)


def verify_pair(row):
    a = row["A"]["action"]
    check(a["op"] == "propose", "missing baseline")
    for arm in ARMS:
        result = row[arm]
        if "pass" in result:
            check(set(result) == {"pass"} and result["pass"] and arm != "A", "ambiguous refusal")
            continue
        p = result["action"]
        check(set(result) == {"action", "error"} and b2.optional_text(result["error"]), "bad verdict")
        check(all(a[k] == p[k] for k in ("track", "need", "invite", "op")), "changed opportunity")
        check(not a["parent"] or a["parent"] == p["parent"], "lost attribution")
        check(p["field"] in old.FIELDS and all(0 < len(p[k].strip()) <= len(p[k]) <= m for k, m in
              (("title", 64), ("method", 240), ("need", 180))), "skill or length")
        if c := CITIES.get(p["need"]):
            check(c["city"] == row["city"] and c["available_year"] <= row["year"], "invisible source")
            check(p["method"].endswith(c["game"]["constraints"]) and p["field"] in c["game"]["skills"],
                  "lost safeguard")
        if arm == "C":
            verify_probe(p)


def intervene(p):
    """Drop known test frames. Do not split arbitrary model prose into fabricated mechanisms."""
    local = CITIES.get(p["need"])
    if local and " Стоп: " not in p["method"]:
        check(p["method"].endswith(local["game"]["check"] + " " + local["game"]["constraints"]),
              "unknown baseline city method")
        return local["game"]["check"], "Local"
    step = p["method"].partition(". ")[0]
    if not local and step in old.STEPS:
        return step, old.STEPS[step]
    key = local["id"] if local else p["need"]
    family, field, _, stop = CHANGES[key, step]
    check(p["field"] == field and f" Стоп: {stop}." in p["method"], "altered intervention")
    return step, family


def diversity(actions, rename=False):
    """Run #10 on the actual changes rather than pilot/stop wording."""
    groups = old.audit.Groups(old.THRESHOLD), old.audit.Groups(old.THRESHOLD)
    scores = {}
    for arm in ARMS:
        source = {}
        for seed, items in actions[arm].items():
            rows = []
            for n, p in enumerate(items, 1):
                step, family = intervene(p)
                h = dict(p, method=step)
                if rename:
                    h["title"] = f"Вывеска {seed}-{arm}-{n}"
                rows.append(dict(hypothesis=h, family=family, created=n, id=n))
            source[seed] = dict(rows=rows, people=0, until=0)
        scored = old.audit.classify(source, old.THRESHOLD, groups)
        check(all(r["pair"] is not None for r in scored), "unscored method")
        scores[arm] = {**old.stats(scored),
                       "worlds": {seed: old.pairs([r for r in scored if r["seed"] == seed])
                                  for seed in source}}
        for g in groups:
            g.freeze()
    return scores


def load(folder, start, count):
    worlds = {}
    for arm in ARMS:
        path = folder / f"{arm.lower()}.jsonl"
        rows = list(map(json.loads, path.read_text(encoding="utf8").splitlines()))
        check(len(rows) == count, "incomplete series")
        worlds[arm] = {}
        for n, w in enumerate(rows):
            seed = start + n
            check((w["arm"], w["seed"], w["people"], w["end"]) ==
                  (arm, seed, [12, 24, 48][n % 3], 78 * 10080), "wrong world or follow-up")
            check(w["initial"] == worlds["A"].get(seed, w)["initial"], "mismatched pair")
            check(bool(w["shadow"]) == (arm == "A"), "missing frozen opportunities")
            for row in w["shadow"]:
                verify_pair(row)
            cohort = w["cohort"]
            check(cohort and all(0 <= x["born"] < 52 * 10080 and (not x["used"] or x["published"])
                  and not (x["published"] and x["stopped"]) and 0 <= x["retries"] <= x["failures"] <= x["steps"]
                  and x["cost_minor"] >= 0 and (not x["published"] or x["steps"] - x["failures"] == 3)
                  for x in cohort), "invalid mature cohort")
            if arm == "C":
                for item in cohort:
                    verify_probe(item["action"])
            if arm == "A":
                check([x["action"] for x in cohort] == [r["A"]["action"] for r in w["shadow"]
                      if not r["A"]["error"]], "baseline diverged from replay")
            worlds[arm][seed] = w
    return worlds


def verify_reference(base, path, start, count):
    """Check the exact #16 driver, not just a rewritten aggregate."""
    reference = b2.load(path, start, count)
    checked = 0
    for seed, world in base.items():
        ref = reference[seed]
        check(ref["initial"] == world["initial"], "mismatched initial reference")
        for p, q in zip(world["shadow"], ref["rows"], strict=True):
            check(p["A"] == {"action":q["a"], "error":q["a_error"]}, "A replay drift")
            check(all(p["B2"].get(k) == q["balanced"][k] for k in ("action", "error", "pass")),
                  "B2 replay drift")
            checked += 1
    return checked


def accepted(row, arm):
    return row[arm].get("action") is not None and row[arm]["error"] is None


def scaled(actions):
    volumes = {s: min(len(actions[k][s]) for k in ARMS) for s in actions["A"]}
    check(all(volumes.values()), "empty comparison world")
    result = {k: {s: rows[:volumes[s]] for s, rows in source.items()} for k, source in actions.items()}
    stats = diversity(result)
    check(stats == diversity(result, rename=True), "titles altered results")
    deltas = {k: {s: round(100 * (stats[k]["worlds"][s] - stats["A"]["worlds"][s]) / size, 6)
                  for s, size in volumes.items()} for k in ARMS[1:]}
    return {"n_per_world": volumes, "scores": stats, "rename_changes": 0,
            "paired_pp": {k: scatter(d.values()) for k, d in deltas.items()},
            "c_minus_b2_pp": scatter([deltas["C"][s] - deltas["B2"][s] for s in volumes])}


def scatter(values):
    x = list(values)
    return {"mean": round(statistics.mean(x), 4), "min": round(min(x), 4), "max": round(max(x), 4),
            "positive": sum(d > 0 for d in x), "negative": sum(d < 0 for d in x)}


def outcomes(rows, rejected):
    n = len(rows)
    total = {k: sum(x[k] for x in rows) for k in ("fit", "steps", "failures", "retries", "work_minutes",
                                                   "cost_minor", "published", "used", "stopped")}
    total.update(links=sum(bool(x["action"]["parent"]) for x in rows),
                 invited=sum(bool(x["action"]["invite"]) for x in rows),
                 joined=sum(x["consent"] is True for x in rows), declined=sum(x["consent"] is False for x in rows),
                 attempted=sum(x["steps"] > 0 for x in rows),
                 local=sum(x["action"]["need"] in CITIES for x in rows),
                 atlas=sum(x["action"]["need"] in CITIES and CITIES[x["action"]["need"]]["city"] in
                           {"lviv", "prague", "istanbul", "tbilisi"} for x in rows))
    rates = {k: round(total[k] * 100 / n, 6)
             for k in ("fit", "published", "used", "links", "stopped", "attempted")}
    rates["accepted"] = round(100 * n / (n + rejected), 6)
    rates["work_uah"] = round(total["cost_minor"] / (100 * n), 6)
    return {"accepted": n, "rejected": rejected, **total, "rates": rates}


def analyze(worlds):
    base = worlds["A"]
    frozen = {k: {s: [r[k]["action"] for r in w["shadow"] if accepted(r, k)]
                  for s, w in base.items()} for k in ARMS}
    live = {k: {s: [r["action"] for r in w["cohort"]] for s, w in worlds[k].items()} for k in ARMS}
    rows = [r for w in base.values() for r in w["shadow"]]
    reasons = {k: {"abstain": Counter(r[k]["pass"] for r in rows if r[k].get("pass")),
                   "rejected": Counter(r[k]["error"] for r in rows if r[k].get("error")),
                   "kept_parents": sum(bool(r["A"]["action"]["parent"]) and accepted(r, k) for r in rows)}
               for k in ARMS}
    totals = {k: outcomes([r for w in series.values() for r in w["cohort"]],
                          sum(len(w["rejections"]) for w in series.values())) for k, series in worlds.items()}
    per = {s: {k: outcomes(worlds[k][s]["cohort"], len(worlds[k][s]["rejections"]))["rates"]
               for k in ARMS} for s in base}
    differences = {k: {metric: scatter(p[k][metric] - p["A"][metric] for p in per.values())
                        for metric in totals[k]["rates"]} for k in ARMS[1:]}
    return {"opportunities": len(rows), "reasons": reasons, "frozen": diversity(frozen),
            "frozen_equal": scaled(frozen), "live": totals, "live_equal": scaled(live),
            "live_paired": differences, "world_rates": per}


def blind(worlds, folder):
    """Fixed ordering; one distinct problem from each world. Share only blind.tsv."""
    rand = random.Random(181815)
    forms, keys, used = [], [], set()
    for w in worlds["A"].values():
        options = [r for r in w["shadow"] if all(accepted(r, k) for k in ARMS)
                   and r["A"]["action"]["need"] not in used]
        rand.shuffle(options)
        other = "A" if len(forms) % 2 == 0 else "B2"
        for row in options:
            methods = {k: row[k]["action"]["method"] for k in ("C", other)}
            if intervene(row["C"]["action"])[0] == intervene(row[other]["action"])[0]:
                continue
            order = list(methods)
            rand.shuffle(order)
            need = row["A"]["action"]["need"]
            used.add(need)
            number = len(forms) + 1
            forms.append((number, need, *(methods[k] for k in order), "…", "…", "…"))
            keys.append((number, *order))
            break
    check(len(forms) >= 12, "not enough distinct blind pairs")
    for name, head, data in [
        ("blind", ["№", "Проблема", "1", "2", "Предпочтение 1/2/равны/ни один", "Смысл и проверка", "Риск"], forms),
        ("key", ["№", "1", "2"], keys),
    ]:
        with (folder / f"{name}.tsv").open("w", encoding="utf8", newline="") as f:
            out = csv.writer(f, delimiter="\t", lineterminator="\n")
            out.writerow(head)
            out.writerows(data)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--seed", type=int, default=183201)
    ap.add_argument("--worlds", type=int, default=12)
    ap.add_argument("--blind", type=Path)
    ap.add_argument("--reference", type=Path)
    args = ap.parse_args()
    batch = load(args.folder, args.seed, args.worlds)
    report = analyze(batch)
    if args.reference:
        report["reference_rows_checked"] = verify_reference(batch["A"], args.reference, args.seed, args.worlds)
    report["sha256"] = {k: hashlib.sha256((args.folder / f"{k.lower()}.jsonl").read_bytes()).hexdigest() for k in ARMS}
    if args.blind:
        blind(batch, args.blind)
    print(json.dumps(report, ensure_ascii=False, indent=2))
