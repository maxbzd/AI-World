"""Парный анализ без присвоения старых исходов новому предложению. Только stdlib."""
import argparse
import csv
import hashlib
import itertools
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LIMITS = {
    "civic": "Замер до и после.",
    "research": "Сравнить с контролем.",
    "venture": "Сверить с обычной услугой.",
    "art": "Показ: сравнить до/после.",
}


def check(ok, explanation):
    if not ok:
        raise ValueError(explanation)


def measure():
    # Проверяем файлы, которые будут исполнены или прочитаны, ДО импорта.
    names = {
        "audit.py": "4bc14115bcce77b6813ee10b56823e849af63c6f",
        "catalog.py": "88cd4960600054193d2465811c6b0a210c33f39f",
        "similarity.py": "a0265cc88fb96b16750545f750413158b6fdbe4a",
        "motifs.tsv": "f73c18a2b4c0da9fcda1a1dbd421db149f91cd65",
        "pairs.tsv": "1fc4e67bd122e24126537880b13b6195a38eb0ae",
        "blind.tsv": "da42691c8cf5756a6e6a6b1aa1f07c6fdb6f0f94",
    }
    root = Path(os.environ["AUDIT_ROOT"]).resolve() / "lab/idea_audit"
    for name, sha in names.items():
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        blob = b"blob %d\0" % len(data) + data
        check(hashlib.sha1(blob).hexdigest() == sha, f"не та версия #10: {name}")
    sys.path.insert(0, str(root))
    import audit
    import catalog
    return audit, catalog


audit, catalog = measure()
THRESHOLD, _ = audit.validation()
STEPS = audit.known_steps()
CITY = {(c["city"], c["problem"]): c for c in map(json.loads, (
    ROOT / "data/initiative-needs/needs.jsonl").read_text(encoding="utf-8").splitlines())}
FIELDS = set(re.findall(r'\("([a-z_]+)",', (
    ROOT / "core/src/life.rs").read_text(encoding="utf-8").split("fn topic")[0]))


def recipes():
    table = {}
    for name in ("methods.txt", "local.txt"):
        for line in (HERE / name).read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            if line.startswith("["):
                key = line[1:-1]
                continue
            family, field, title, step, stop = line.split("|")
            check((key, step) not in table, f"повтор способа: {step}")
            table[key, step] = family, field, title, stop
    return table


RECIPES = recipes()


def inspect(row):
    a, b = row["a"], row["b"]
    check(isinstance(a, dict), "нет исходного действия")
    check((b is None) == bool(row["pass"]) and not (row["pass"] and row["b_error"]),
          "пропуск не может иметь ответ или вердикт")
    for h in (a, b):
        if h is None:
            continue
        check(h["op"] == "propose" and h["track"] in LIMITS and h["field"] in FIELDS,
              "неверное действие или навык")
        for key, limit in (("need", 180), ("method", 240), ("title", 64)):
            check(0 < len(h[key].strip()) <= len(h[key]) <= limit, f"ошибка длины {key}")
    need = a["need"]
    card = CITY.get((row["city"], need))
    if card:
        year = (date(2019, 1, 1) + timedelta(minutes=row["created"])).year
        check(card["available_year"] <= year, "источник из будущего")
        key, game = card["id"], card["game"]
        step, constraints = game["check"], game["constraints"]
        tail = f"{step} {constraints}"
        with_intro = f"{catalog.INTRO[a['track']]} {tail}"
        check(a["method"] == (with_intro if len(with_intro) <= 240 else tail),
              "изменена исходная городская проверка")
        family = "Local"
    else:
        key, constraints = need, ""
        step, sep, _ = a["method"].partition(". ")
        check(sep and step in STEPS, "неизвестная задача, город или способ A")
        family = STEPS[step]
    row["kind"] = "city" if card else "common"
    row["a_step"], row["a_family"] = step, family
    if b is None:
        return
    check(all(a[k] == b[k] for k in ("need", "track", "invite")) and b["parent"] is None,
          "варианты несопоставимы")
    step = b["method"].split(". ", 1)[0]
    check((key, step) in RECIPES, "нет такого вмешательства")
    family, field, title, stop = RECIPES[key, step]
    expected = f"{step}. {LIMITS[b['track']]} Стоп: {stop}. {constraints}".rstrip()
    check(b["method"] == expected and b["field"] == field and b["title"] == title,
          "вмешательство, проверка или ограничение не соответствуют записи")
    row["b_step"], row["b_family"], row["stop"] = step, family, stop


def load(path, start):
    worlds = {}
    with path.open(encoding="utf-8") as src:
        for i, line in enumerate(src):
            w = json.loads(line)
            check((w["seed"], w["people"], w["weeks"], w["until"])
                  == (start + i, (12, 24, 48)[i % 3], 52, 52 * 10080), "не тот протокол")
            for k, r in enumerate(w["rows"], 1):
                check(r["id"] == k and 0 <= r["created"] <= w["until"], "ID или время")
                inspect(r)
                r["seed"] = w["seed"]
            worlds[w["seed"]] = w
    check(len(worlds) == 12, "неполная серия")
    return worlds


def paired(w):
    return [r for r in w["rows"] if not (r["a_error"] or r["pass"] or r["b_error"])]


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render_pair(items):
    first, second = items
    return "\n".join((first[0]["a"]["need"], "1. " + first[0][first[1]]["method"],
                      "2. " + second[0][second[1]]["method"]))


def blind(worlds):
    # 12 прямых сравнений и 6+6 внутренних, из последних по 2 контроля
    # с тем же вмешательством при иной проверке. Уникальные нужды внутри типа.
    groups = defaultdict(list)
    for w in worlds.values():
        for row in paired(w):
            groups[row["a"]["need"]].append(row)
    pool = defaultdict(list)

    def record(kind, x, y):
        sig = [audit.signature(r[k + "_step"], True) for r, k in (x, y)]
        pair = [x, y]
        tag = digest(render_pair(pair))
        if int(tag[0], 16) % 2:
            pair.reverse()
        pool[kind].append((audit.similarity(*sig), tag, pair))

    for rows in groups.values():
        for r in rows:
            record("ab", (r, "a"), (r, "b"))
        for k in ("a", "b"):
            for x, y in itertools.combinations(rows, 2):
                if x[k]["method"] != y[k]["method"]:
                    same = x[k + "_step"] == y[k + "_step"]
                    record(k + ("0" if same else "1"), (x, k), (y, k))

    chosen = []
    seen = defaultdict(set)
    for kind, count in (("ab", 12), ("a0", 2), ("b0", 2), ("a1", 4), ("b1", 4)):
        for score, tag, pair in sorted(pool[kind], key=lambda x: (-x[0], x[1])):
            need = pair[0][0]["a"]["need"]
            group = kind if kind == "ab" else kind[0]
            if need not in seen[group]:
                seen[group].add(need)
                chosen.append((digest(render_pair(pair)), kind, score, pair))
                count -= 1
                if not count:
                    break
        check(count == 0, f"недостаточно пар {kind}")
    return sorted(chosen)


def questionnaire(sample):
    return "\n\n".join(f"{n:02d}. {render_pair(pair)}"
                       for n, (_, _, _, pair) in enumerate(sample, 1))


def borderline(worlds, sample):
    """Дополнительная диагностика после расчёта; не меняет правила успеха."""
    groups = defaultdict(dict)
    for w in worlds.values():
        for r in paired(w):
            for k in ("a", "b"):
                groups[r[k]["need"]].setdefault(r[k]["method"], (r, k))
    excluded = {tuple(sorted(r[k]["method"] for r, k in pair)) for _, _, _, pair in sample}
    choices = []
    for methods in groups.values():
        candidates = []
        for x, y in itertools.combinations(methods.values(), 2):
            pair = [x, y]
            texts = tuple(sorted(r[k]["method"] for r, k in pair))
            if texts in excluded:
                continue
            s = audit.similarity(*(audit.signature(t, True) for t in texts))
            if int(digest(render_pair(pair))[0], 16) % 2:
                pair.reverse()
            candidates.append((abs(THRESHOLD - s), digest(render_pair(pair)), s, pair))
        if candidates:
            choices.append(min(candidates))
    return sorted((tag, "extra", s, pair) for _, tag, s, pair in sorted(choices)[:6])


def classify(worlds, mode="full", only_a=False):
    groups = audit.Groups(THRESHOLD), audit.Groups(THRESHOLD)
    result = {}
    for side in ("a",) if only_a else ("a", "b"):
        source = {}
        for seed, w in worlds.items():
            rows = []
            entries = [r for r in w["rows"] if not r["a_error"]] if only_a else paired(w)
            for r in entries:
                h = r[side].copy()
                if mode == "step":
                    h["method"] = r[side + "_step"]
                elif mode == "titles":
                    h["title"] = f"Другая вывеска {seed}-{r['id']}-{side}"
                rows.append(dict(id=r["id"], created=r["created"], hypothesis=h,
                                 kind=r["kind"], family=r[side + "_family"]))
            source[seed] = dict(people=w["people"], until=w["until"], rows=rows)
        data = audit.classify(source, THRESHOLD, groups)
        check(all(r["pair"] is not None for r in data), "неклассифицированная пара")
        result[side] = data
        for g in groups:
            g.freeze()
    return result


def pairs(rows):
    return audit.variety(r["pair"] for r in rows)[2]


# После первичного расчёта: не меняют критерии, проверяют чувствительность
# к количеству семейств в новом словаре. Local — один неизвестный способ на задачу.
BROAD = {family: category for category, labels in (
    ("information", "Signal Map Archive"),
    ("coordination", "Match Pool Relay Schedule Contract"),
    ("probe", "Model Trial Train"),
    ("redesign", "Fit Process"),
    ("catalog", "Local"),
) for family in labels.split()}


def stats(rows):
    n = len(rows)
    counts = Counter(r["pair"] for r in rows)
    families = Counter(r["family"] for r in rows)
    broad = [(r["literal"][0], BROAD[r["family"]]) for r in rows]
    return {
        "n": n, "needs": len({r["literal"][0] for r in rows}),
        "pairs": pairs(rows), "repeats": n - pairs(rows),
        "top": max(counts.values(), default=0),
        "structural": len({(r["literal"][0], r["family"]) for r in rows}),
        "broad": len(set(broad)), "broad_mix": dict(Counter(k for _, k in broad)),
        "links": sum(r["hypothesis"]["parent"] is not None for r in rows),
        "top_family": families.most_common(1),
        "families": dict(sorted(families.items())),
    }


def analyze(worlds):
    attempts = [r for w in worlds.values() for r in w["rows"]]
    a = classify(worlds, only_a=True)["a"]
    if min(worlds) == 17101:
        check((len(a), pairs(a)) == (448, 103), "не воспроизведена контрольная точка #10")
    full = classify(worlds)
    steps = classify(worlds, "step")
    titles = classify(worlds, "titles")
    for side in ("a", "b"):
        check([r["pair"] for r in full[side]] == [r["pair"] for r in titles[side]],
              "замена заголовков изменила классы")
    check([(r["seed"], r["id"]) for r in full["a"]]
          == [(r["seed"], r["id"]) for r in full["b"]], "разные ситуации")
    result = {
        "attempts": len(attempts), "baseline_accepted": len(a), "baseline_pairs": pairs(a),
        "candidate_accepted": sum(not (r["pass"] or r["b_error"]) for r in attempts),
        "errors": {k: dict(Counter(r[k] for r in attempts if r[k]))
                   for k in ("a_error", "b_error", "pass")},
        "support": len(full["a"]) / len(a) if a else 0,
        "title_changes_in_classes": 0,
        "per_world": {seed: [pairs([r for r in full[side] if r["seed"] == seed])
                             for side in ("a", "b")] for seed in worlds},
    }
    for kind in ("both", "common", "city"):
        def select(rows):
            return [r for r in rows if kind == "both" or r["kind"] == kind]
        result[kind] = {s: {**stats(select(full[s])), "step": pairs(select(steps[s]))}
                        for s in ("a", "b")}
    return result


def flags(result):
    a = result["both"]["a"]
    b = result["both"]["b"]
    return {
        "support": result["support"] >= .9,
        "gain": b["pairs"] * 5 >= a["pairs"] * 6,
        "step": b["step"] > a["step"],
        "structural": b["structural"] > a["structural"],
        "top": b["top"] <= a["top"],
        "repeats": b["repeats"] <= a["repeats"],
        "titles": result["title_changes_in_classes"] == 0,
    }


def reviews(sample, path=HERE / "review.tsv"):
    with path.open(encoding="utf-8") as f:
        labels = list(csv.DictReader(f, delimiter="\t"))
    check(len(labels) == len(sample) == 30, "неполная разметка")
    direct = {"a": Counter(), "b": Counter()}
    internal = {"a": Counter(), "b": Counter()}
    verdicts = defaultdict(Counter)
    disagreements = []
    for i, (row, (tag, kind, _, pair)) in enumerate(zip(labels, sample), 1):
        check(row["id"] == f"{i:02}" and row["sha256"] == tag and row["why"].strip(),
              "разметка от другой пары")
        check(row["relation"] in {"same", "different", "unclear"}, "неизвестное отношение")
        section = kind if kind in ("ab", "extra") else kind[0] * 2
        verdicts[section][row["relation"]] += 1
        for (r, k), col in zip(pair, ("first", "second")):
            value = row[col]
            check(value in {"ok", "bad", "metric", "unsure", "limit"}, "неизвестное качество")
            if section == "ab":
                direct[k][value] += 1
            elif section in ("aa", "bb"):
                internal[k][value] += 1
        sim = audit.similarity(*(audit.signature(r[k]["method"], True) for r, k in pair))
        expected = "same" if sim >= THRESHOLD else "different"
        if row["relation"] not in ("unclear", expected):
            disagreements.append([i, round(sim, 6), row["relation"]])
    return {"quality_ab": direct, "quality_within": internal, "relations": verdicts, "conflicts": disagreements}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("calibration", type=Path)
    cli.add_argument("holdout", type=Path)
    cli.add_argument("--blind", action="store_true", help="выдать обезличенную анкету без ключа")
    args = cli.parse_args()
    held = load(args.holdout, 95101)
    fixed = blind(held)
    sample = fixed + borderline(held, fixed)
    if args.blind:
        print(questionnaire(sample))
        return
    calibration = analyze(load(args.calibration, 17101))
    holdout = analyze(held)
    review = reviews(sample)
    q = review["quality_ab"]
    criteria = flags(holdout)
    criteria["meaning"] = q["b"]["bad"] + q["b"]["limit"] <= q["a"]["bad"] + q["a"]["limit"]
    fingerprints = [hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                    for p in (args.calibration, args.holdout)]
    report = dict(threshold=THRESHOLD, sha256=fingerprints, calibration=calibration, holdout=holdout,
                  review=review, gates=criteria, promising=all(criteria.values()))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
