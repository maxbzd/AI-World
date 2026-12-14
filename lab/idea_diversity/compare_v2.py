"""Отложенная проверка B2; A, B1 и отключённая персонализация в том же журнале."""
import argparse
import csv
import json
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import compare as v1

CHECK = v1.check
HERE = Path(__file__).resolve().parent
FIELDS = v1.FIELDS
POLICIES = ("balanced", "flat")
FRAMES = {
    "research": "Пилот и контроль.",
    "civic": "Малый пилот: до/после.",
    "venture": "Опыт и обычный порядок.",
    "art": "Показ с пробой и замером.",
}
U64 = (1 << 64) - 1
HOLDS = (96701, 18)
KINDS = ("common", "city")


def refined_catalog():
    changes = {}
    for line in (HERE / "refinements.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            title, step, stop = line.split("|")
            CHECK(title not in changes, "повтор уточнения")
            changes[title] = step, stop
    recipes = {}
    for (key, step), (family, field, title, stop) in v1.RECIPES.items():
        step, stop = changes.pop(title, (step, stop))
        CHECK((key, step) not in recipes, "две версии одного вмешательства")
        recipes[key, step] = family, field, title, stop
    CHECK(not changes, "уточнение неизвестного способа")
    return recipes


REFINED = refined_catalog()


def uint(value, minimum=0, maximum=U64):
    return type(value) is int and minimum <= value <= maximum


def optional_text(value):
    return value is None or (isinstance(value, str) and bool(value.strip()))


def validate_outcome(r, arm):
    result = r[arm]
    CHECK(isinstance(result, dict) and set(result) == {"mode", "action", "error", "pass", "evidence"},
          "неверная запись варианта")
    p, error, abstained, facts = (result[key] for key in ("action", "error", "pass", "evidence"))
    CHECK(optional_text(error) and optional_text(abstained), "неверный тип вердикта")
    a = r["a"]
    if p is not None:
        CHECK(isinstance(p, dict) and set(p) == set(a)
              and isinstance(p["method"], str) and p["op"] == "propose"
              and all(p[k] is None or uint(p[k], 1, (1 << 32) - 1) for k in ("invite", "parent")),
              "неверное действие или ID ссылки")
    if a["parent"] is not None:
        CHECK(result["mode"] == "protected" and p == a and error == r["a_error"]
              and facts is None and abstained is None, "переписана исходная ссылка")
        return r["a_step"], r["a_family"]
    if p is None:
        CHECK(result["mode"] == "abstain" and abstained and error is None and facts is None,
              "неверный добровольный отказ")
        return None, None

    CHECK(result["mode"] == "candidate" and abstained is None and isinstance(facts, dict),
          "несогласованный результат")
    CHECK(p["parent"] is None,
          "неверное действие или приписан новый источник")
    CHECK(all(p[k] == a[k] for k in ("need", "track", "invite")), "нарушена пара")
    CHECK(set(facts) == {"profession", "practice", "learned"}
          and type(facts["profession"]) is bool
          and type(facts["practice"]) in (int, float) and 0 <= facts["practice"] <= 100
          and (facts["learned"] is None or uint(facts["learned"], 1, (1 << 32) - 1)),
          "неверное свидетельство навыка")
    local = v1.CITY.get((r["city"], a["need"]))
    key, constraints = (local["id"], local["game"]["constraints"]) if local else (a["need"], "")
    step, _, _ = p["method"].partition(". ")
    CHECK((key, step) in REFINED, "нет такого вмешательства V2")
    family, field, title, stop = REFINED[key, step]
    full = f"{step}. {FRAMES[p['track']]} Стоп: {stop}. {constraints}".rstrip()
    CHECK(p["field"] == field and p["title"] == title and p["method"] == full
          and len(p["method"]) <= 240, "изменены способ, критерий, навык или условие")
    return step, family


def validate_record(r, seq, at, horizon):
    CHECK(uint(r["id"], 1) and r["id"] == seq and uint(r["owner"], 1, (1 << 32) - 1),
          "неверный ID попытки или автора")
    CHECK(uint(r["created"], at, horizon), "нарушен порядок времени")
    CHECK(isinstance(r["city"], str) and r["city"].strip(), "нет города")
    CHECK(all(optional_text(r[k]) for k in ("a_error", "b_error", "pass")), "неверный тип вердикта V1")
    v1.inspect(r)
    for side in ("a", "b"):
        p = r[side]
        if p is not None:
            CHECK(all(p[k] is None or uint(p[k], 1, (1 << 32) - 1) for k in ("invite", "parent")),
                  "неверный ID в действии")
    for arm in POLICIES:
        r[arm + "_step"], r[arm + "_family"] = validate_outcome(r, arm)


def load(path, start, count):
    worlds = {}
    with path.open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            w = json.loads(line)
            CHECK(w["schema"] == "idea-diversity/v2" and w["pack"] == "kyiv-2019"
                  and (w["seed"], w["people"], w["weeks"], w["until"])
                  == (start + i, (12, 24, 48)[i % 3], 52, 524160)
                  and all(uint(w[k], 1) for k in ("seed", "people", "weeks", "until", "initial", "digest"))
                  and isinstance(w["rows"], list) and w["rows"], "не тот мир или протокол")
            at = 0
            for j, r in enumerate(w["rows"], 1):
                validate_record(r, j, at, w["until"])
                at = r["created"]
                r["seed"] = w["seed"]
            worlds[w["seed"]] = w
    CHECK(len(worlds) == count, "неполная или лишняя серия")
    return worlds


def accepted(r, arm):
    if arm in POLICIES:
        return (r[arm]["action"] is not None and r[arm]["error"] is None)
    return r[arm + "_error"] is None and r[arm] is not None


def project(worlds, arm, keep=lambda _: True):
    result = {}
    for seed, w in worlds.items():
        rows = []
        for r in w["rows"]:
            if not (accepted(r, "a") and accepted(r, arm) and keep(r)):
                continue
            p = r[arm]["action"] if arm in POLICIES else r[arm]
            rows.append(dict(r, b=p, b_error=None, **{
                "pass": None, "b_step": r[arm + "_step"], "b_family": r[arm + "_family"],
            }))
        result[seed] = dict(w, rows=rows)
    return result


def flatten(worlds):
    return [r for w in worlds.values() for r in w["rows"]]


def boot(deltas):
    rng = random.Random(5193)
    n = len(deltas)
    means = sorted(statistics.mean(rng.choices(deltas, k=n)) for _ in range(2000))
    return {"mean": round(statistics.mean(deltas), 4),
            "percentile_95": [round(x, 4) for x in (means[49], means[1949])],
            "wins": sum(d > 0 for d in deltas), "ties": deltas.count(0), "losses": sum(d < 0 for d in deltas)}


def rename_check(worlds, expected):
    fake = {}
    for seed, w in worlds.items():
        rows = []
        for r in w["rows"]:
            replacement = {k: dict(r[k], title=f"Вывеска {seed}-{r['id']}-{k}",
                                    field="editing" if r[k]["field"] == "coding" else "coding")
                           for k in ("a", "b")}
            rows.append(dict(r, **replacement))
        fake[seed] = dict(w, rows=rows)
    control = v1.classify(fake)
    changes = sum(x["pair"] != y["pair"] for s in ("a", "b")
                  for x, y in zip(expected[s], control[s], strict=True))
    CHECK(changes == 0, "переименование изменило классы")
    return changes


def summary(worlds, full_report=False):
    full = v1.classify(worlds)
    simple = v1.classify(worlds, "step")
    stats = {}
    for kind in ("all", *KINDS):
        stats[kind] = {}
        for key in ("a", "b"):
            pred = lambda r: kind == "all" or r["kind"] == kind
            values = v1.stats([r for r in full[key] if pred(r)])
            values["step"] = v1.pairs([r for r in simple[key] if pred(r)])
            stats[kind][key] = values
    if full_report:
        stats["control_changes"] = rename_check(worlds, full)
        stats["per_world"] = {
            seed: [v1.pairs([r for r in full[arm] if r["seed"] == seed]) for arm in ("a", "b")]
            for seed in worlds
        }
        stats["paired_world_difference"] = boot([b - a for a, b in stats["per_world"].values()])
    return stats


def evidence(r, a):
    ev = r[a]["evidence"]
    return ev is not None and (ev["profession"] or ev["practice"] > 0 or ev["learned"] is not None)


def base_parity(worlds):
    raw = v1.classify(worlds, only_a=True)["a"]
    CHECK((len(raw), v1.pairs(raw)) == (448, 103),
          "не воспроизведена шкала #10")


def analyze(worlds, full_report=False):
    attempts = flatten(worlds)
    counts = {}
    for arm in ("a", "b", *POLICIES):
        counts[arm] = {
            "accepted": sum(accepted(r, arm) for r in attempts),
            "rejected": dict(Counter(e for r in attempts
                                    if (e := r[arm]["error"] if arm in POLICIES else r[arm + "_error"]))),
            "abstained": dict(Counter(e for r in attempts
                                     if (e := r[arm]["pass"] if arm in POLICIES else r.get("pass") if arm == "b" else None))),
        }
    primary = summary(project(worlds, "balanced"), full_report)
    changed = summary(project(worlds, "balanced", lambda r: r["balanced"]["mode"] == "candidate"), full_report)
    common = lambda r: all(accepted(r, k) for k in ("b", *POLICIES))
    overlap = {arm: summary(project(worlds, arm, common)) for arm in ("b", *POLICIES)}
    open_rows = [r for r in attempts if common(r) and accepted(r, "a") and r["balanced"]["mode"] == "candidate"]
    before_judge = [r for r in attempts if all(r[k]["mode"] == "candidate" for k in POLICIES)]
    def fits(rows):
        return {"n": len(rows), "evidence": {a: sum(evidence(r, a) for r in rows) for a in POLICIES},
                "different_choices": sum(r["flat"]["action"] != r["balanced"]["action"] for r in rows)}
    links = sum(r["a"]["parent"] is not None and accepted(r, "a") for r in attempts)
    protect = sum(r["balanced"]["mode"] == "protected" and accepted(r, "balanced") for r in attempts)
    return {"attempts":len(attempts), "counts": counts, "links_a": links, "links_preserved": protect,
            "primary":primary, "changed":changed, "same_support":overlap,
            "ablation": {"before_judge": fits(before_judge), "all_accepted": fits(open_rows)}}


def criteria(summary):
    primary = summary["primary"]
    ab, changed = primary["all"], summary["changed"]["all"]
    a, b = ab["a"], ab["b"]
    s, t = primary["common"]["a"], primary["common"]["b"]
    gain = lambda results: results["b"]["pairs"] * 5 >= results["a"]["pairs"] * 6
    return {
        "coverage": b["n"] * 100 >= summary["counts"]["a"]["accepted"] * 98,
        "gain": gain(ab) and gain(changed),
        "no_frames": b["step"] > a["step"] and changed["b"]["step"] > changed["a"]["step"],
        "structure": b["structural"] > a["structural"] and b["broad"] > a["broad"]
            and changed["b"]["structural"] > changed["a"]["structural"] and changed["b"]["broad"] > changed["a"]["broad"],
        "duplicates": b["repeats"] <= a["repeats"] and b["top"] <= a["top"],
        "coordination": t["broad_mix"].get("coordination", 0) <= s["broad_mix"].get("coordination", 0),
        "protect_links": summary["links_preserved"] == summary["links_a"],
        "rename_control": primary["control_changes"] == summary["changed"]["control_changes"] == 0,
        "personal_fit": all(f["evidence"]["balanced"] > f["evidence"]["flat"]
                            for f in summary["ablation"].values()),
    }


def near_and_far(worlds):
    changed = project(worlds, "balanced", lambda r: r["balanced"]["mode"] == "candidate")
    near = v1.blind(changed)
    borderline = v1.borderline(changed, near)
    # Не брать те же прямые строки либо дубликаты текста. Для качества
    # отдельно 12 непохожих пар: город/обычная × Art/Civic/другое.
    def text_key(pair):
        return pair[0][0]["a"]["need"], tuple(sorted(r[k]["method"] for r, k in pair))
    excluded = {text_key(pair) for _, _, _, pair in near + borderline}
    groups = defaultdict(list)
    for r in flatten(changed):
        score = v1.audit.similarity(*(v1.audit.signature(r[k + "_step"], True) for k in ("a", "b")))
        tag = v1.digest(r["a"]["need"] + "\n" + r["a"]["method"] + "\n" + r["b"]["method"])
        a, b = (r, "a"), (r, "b")
        pair = [a, b] if int(tag[0], 16) % 2 else [b, a]
        if text_key(pair) in excluded:
            continue
        track = r["a"]["track"]
        groups[r["kind"], track if track in ("art", "civic") else "other"].append(
            (score, v1.digest(v1.render_pair(pair)), pair))
    far = []
    for kind in KINDS:
        for track in ("art", "civic", "other"):
            # Потребность уникальна внутри страты, а не между стратами:
            # иначе ранняя Art может исчерпать оба варианта поздней Civic.
            used = set()
            candidates = sorted(groups[kind, track], key=lambda p: (p[0], p[1]))
            n = 0
            for score, tag, pair in candidates:
                need = pair[0][0]["a"]["need"]
                if need not in used:
                    used.add(need)
                    far.append((tag, "far", score, pair))
                    n += 1
                if n == 2:
                    break
            CHECK(n == 2, f"нет двух отдалённых пар {kind}/{track}")
    return near + borderline + sorted(far)


def read_editorial(sample, labels):
    # Отдельно машинная классификация, ручная редактура ИИ, проверка
    # человеком. В лаборатории хранится только вторая, предварительная.
    truth = {"close": {"a": Counter(), "b": Counter()}, "far": {"a": Counter(), "b": Counter()}}
    relations = defaultdict(Counter)
    disagreements = []
    with labels.open(encoding="utf-8") as f:
        data = list(csv.DictReader(f, delimiter="\t"))
    CHECK(len(data) == len(sample) == 42, "не весь лист редакторской проверки")
    for i, (entry, (tag, flavor, _, pair)) in enumerate(zip(data, sample, strict=True), 1):
        CHECK(entry["id"] == f"{i:02}" and entry["sha256"] == tag and entry["why"].strip(),
              "разметка не соответствует предъявленной паре")
        rel = entry["relation"]
        CHECK(rel in {"same", "different", "unclear"}, "неизвестное отношение")
        group = {"ab": "close", "a0": "aa", "a1": "aa", "b0": "bb", "b1": "bb"}.get(flavor, flavor)
        relations[group][rel] += 1
        for (_, side), column in zip(pair, ("first", "second"), strict=True):
            status = entry[column]
            CHECK(status in {"ok", "bad", "metric", "limit", "unsure"}, "неверная оценка качества")
            if group in truth:
                truth[group][side][status] += 1
        score = v1.audit.similarity(*(v1.audit.signature(r[k]["method"], True) for r, k in pair))
        model = "same" if score >= v1.THRESHOLD else "different"
        if rel != "unclear" and rel != model:
            disagreements.append([i, round(score, 6), rel])
    marks = {g: editorial_gate(counts) for g, counts in truth.items()}
    return dict(provenance="independent AI editorial judgement; human review not run",
                quality=truth, relations=relations, conflicts=disagreements, gates=marks,
                human_validation=False)


def editorial_gate(counts):
    a, b = counts["a"], counts["b"]
    return {"meaning": b["bad"] + b["limit"] <= a["bad"] + a["limit"],
            "measure": b["metric"] <= a["metric"], "uncertain": b["unsure"] <= a["unsure"]}


def file_digest(p):
    return v1.digest(p.read_text(encoding="utf-8"))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("calibration", type=Path)
    cli.add_argument("regression", type=Path)
    cli.add_argument("holdout", type=Path)
    cli.add_argument("--blind", action="store_true", help="вывод слепой анкеты вместо отчёта")
    args = cli.parse_args()
    manifest = HERE / "frozen_v2.json"
    expected = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else None
    if expected is not None:
        CHECK(file_digest(args.holdout) == expected["holdout"], "отложенный вход отличается от оригинала")
    held = load(args.holdout, *HOLDS)
    sample = near_and_far(held)
    if args.blind:
        print(v1.questionnaire(sample))
        return
    cal = load(args.calibration, 17101, 12)
    base_parity(cal)
    dev = load(args.regression, 95101, 12)
    primary = analyze(held, True)
    review = read_editorial(sample, HERE / "review_v2.tsv")
    hashes = {k: file_digest(getattr(args, k)) for k in ("calibration", "regression", "holdout")}
    CHECK(expected is not None and hashes == expected, "прогон отличается от опубликованных контрольных хешей")
    gates = criteria(primary)
    verdict = all(gates.values()) and all(all(x.values()) for x in review["gates"].values())
    report = dict(sha256=hashes, threshold=v1.THRESHOLD, calibration=analyze(cal),
                  regression=analyze(dev), holdout=primary, gates=gates, editorial=review,
                  achieves_quantitative_gates=all(gates.values()),
                  suitable_for_human_review=verdict, verified_human_standard=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"Невозможно проверить: {exc}") from exc
