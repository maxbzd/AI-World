"""Аудит JSONL из core/examples/idea_audit.rs, только стандартная библиотека."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .catalog import catalogs, verified_id
    from .similarity import PROTOCOL, signature, similarity, validation
else:
    from catalog import catalogs, verified_id
    from similarity import PROTOCOL, signature, similarity, validation

HORIZON = 26 * 7 * 24 * 60
STAGES = {"draft", "prototype", "testing", "ready", "published", "stopped"}


def count(value, minimum=0):
    return type(value) is int and value >= minimum


def check_world(w, worlds):
    if w["schema"] != "idea-audit/v1" or not count(w["seed"]) or w["seed"] in worlds:
        raise ValueError("неверная схема либо повтор или некорректный seed")
    if not count(w["people"], 1) or not count(w["weeks"]) or not count(w["until"]):
        raise ValueError("некорректное население или срок мира")
    tag = w.get("catalog")
    if not isinstance(tag, str) or len(tag) != 16 or any(c not in "0123456789abcdef" for c in tag):
        raise ValueError("неверный или отсутствующий хеш каталога")
    projects = {p["id"]: p for p in w["rows"]}
    if len(projects) != len(w["rows"]):
        raise ValueError(f"повтор ID проекта в мире {w['seed']}")
    for i, row in projects.items():
        ref = f"{w['seed']}#{i}"
        h, outcome = row["hypothesis"], row["outcome"]
        if (not count(i, 1) or not count(row["owner"]) or not count(row["created"])
                or any(not isinstance(s, str) for s in
                       (row["origin"], row["city"], h["need"], h["method"], h["track"]))):
            raise ValueError(f"некорректная карточка {ref}")
        pub, used = outcome["published_at"], outcome["first_used_at"]
        if (row["created"] > w["until"] or outcome["stage"] not in STAGES
                or (pub is not None) != (outcome["stage"] == "published")
                or (pub is not None and (not count(pub) or not row["created"] <= pub <= w["until"]))
                or not count(outcome["users"]) or (used is not None) != (outcome["users"] > 0)
                or (used is not None and (not count(used) or pub is None or not pub <= used <= w["until"]))):
            raise ValueError(f"несогласованные результаты {ref}")
        parent = h["parent"]
        if parent is not None:
            source = projects[parent]["outcome"]["published_at"] if parent in projects else None
            if not count(parent, 1) or parent >= i or not count(source) or source > row["created"]:
                raise ValueError(f"неверный предшественник {ref}")


def load(path):
    worlds = {}
    with path.open(encoding="utf-8-sig") as src:
        for number, line in enumerate(src, 1):
            if not line.strip():
                continue
            try:
                w = json.loads(line)
                check_world(w, worlds)
                worlds[w["seed"]] = w
            except (KeyError, ValueError, TypeError) as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc
    return worlds


class Groups:
    """Ближайший неподвижный представитель; не замыкаем цепочки A≈B≈C."""
    def __init__(self, threshold):
        self.threshold = threshold
        self.representatives = []
        self.labels = {}
        self.frozen = None

    def freeze(self):
        self.frozen = len(self.representatives)

    def assign(self, key):
        if key is None:
            return None
        if key not in self.labels:
            best, label = 0, len(self.representatives)
            for i, ref in enumerate(self.representatives):
                # В сравнении версий сначала ищем совпадения в A. Новые
                # представители B не должны вытеснять подходящий класс A.
                if i == self.frozen and best:
                    break
                score = similarity(key, ref)
                if score >= self.threshold and score > best:
                    best, label = score, i
            if label == len(self.representatives):
                self.representatives.append(key)
            self.labels[key] = label
        return self.labels[key]


def known_steps():
    # Замороженные тексты шагов MockMind и восемь приёмов. Не влияют на сходство.
    with Path(__file__).with_name("motifs.tsv").open(encoding="utf-8") as f:
        return {row["action"]: row["motif"] for row in csv.DictReader(f, delimiter="\t")}


def known_motifs():
    return {signature(action, True).intervention_key(): motif for action, motif in known_steps().items()}


def classify(worlds, threshold, groups=None):
    needs, methods = groups if groups is not None else (Groups(threshold), Groups(threshold))
    motifs = known_motifs()
    rows = []
    for seed, w in sorted(worlds.items()):
        sources = {}
        for p in sorted(w["rows"], key=lambda p: (p["created"], p["id"])):
            h = p["hypothesis"]
            need = signature(h["need"])
            method = signature(h["method"], True)
            pair = (needs.assign(need), methods.assign(method)) if need and method else None
            sources[p["id"]] = pair
            parent = sources.get(h["parent"])
            rows.append({
                "transfer": parent is not None and pair is not None and parent[0] != pair[0],
                "motif": motifs.get(method.intervention_key()) if method else None,
                **p, "seed": seed, "people": w["people"], "until": w["until"], "catalog": w.get("catalog"),
                "pair": pair, "literal": (h["need"], h["method"]), "track": h["track"],
            })
    return rows


def ratio(num, denom):
    return round(num / denom, 6) if denom else None


def variety(keys):
    pairs, needs, methods = set(), set(), set()
    recombinations = 0
    for need, method in keys:
        if (need, method) not in pairs and need in needs and method in methods:
            recombinations += 1
        pairs.add((need, method))
        needs.add(need)
        methods.add(method)
    return len(needs), len(methods), len(pairs), recombinations


def metrics(rows):
    n = len(rows)
    valid = [r for r in rows if r["pair"] is not None]
    scored = len(valid)
    literals = {r["literal"] for r in valid}
    needs, methods, pairs, recombined = variety(r["pair"] for r in valid)
    known = [(r["pair"][0], r["motif"]) for r in valid if r["motif"]]
    _, motifs, motif_pairs, motif_recombined = variety(known)
    authors = Counter((r["seed"], r["owner"]) for r in rows)
    published = sum(r["outcome"]["published_at"] is not None for r in rows)
    adopted = sum(r["outcome"]["users"] > 0 for r in rows)
    mature = [r for r in rows if r["created"] + HORIZON <= r["until"]]
    used_26 = sum(r["outcome"]["first_used_at"] is not None and
                  r["outcome"]["first_used_at"] <= r["created"] + HORIZON for r in mature)
    return {
        "proposals": n, "unscored": n - scored,
        "exact_repeats": scored - len(literals),
        "paraphrase_candidates": len(literals) - pairs,
        "needs": needs, "methods": methods, "combinations": pairs,
        "recombinations": recombined, "combination_share": ratio(pairs, n),
        "known_motif_rows": len(known), "motifs": motifs,
        "motif_pairs": motif_pairs, "motif_recombinations": motif_recombined,
        "authors": len(authors), "top_author_share": ratio(max(authors.values(), default=0), n),
        "author_hhi": ratio(sum(c ** 2 for c in authors.values()), n ** 2),
        "linked": sum(r["hypothesis"]["parent"] is not None for r in rows),
        "transfers": sum(r["transfer"] for r in rows),
        "published": published, "adopted": adopted,
        "uses": sum(r["outcome"]["users"] for r in rows),
        "adopted_of_published": ratio(adopted, published),
        "eligible_26w": len(mature), "adopted_26w": used_26,
        "adopted_of_eligible_26w": ratio(used_26, len(mature)),
    }


def rarefaction(n, occurrences, sizes):
    # Математическое ожидание числа разных сочетаний в k единицах
    # (строках или целых мирах) без возвращения. Классы заморожены.
    histogram = Counter(occurrences)
    result = []
    for k in sorted(set(sizes)):
        if 0 < k <= n:
            total = math.comb(n, k)
            unique = sum(m * (total - math.comb(n - count, k))
                         for count, m in histogram.items()) / total
            result.append({"n": k, "expected_combinations": unique})
    return result


def sensitivity(rows, sizes=None):
    n = len(rows)
    counts = Counter(r["pair"] for r in rows if r["pair"] is not None)
    points = rarefaction(n, counts.values(), sizes if sizes is not None else (10, 25, 50, 100, 200, n))
    return [{"n": x["n"], "expected_combinations": round(x["expected_combinations"], 4),
             "expected_share": ratio(x["expected_combinations"], x["n"])} for x in points]


def world_sensitivity(rows, n):
    presence = {(r["seed"], r["pair"]) for r in rows if r["pair"] is not None}
    counts = Counter(pair for _, pair in presence)
    return [{"n": x["n"], "expected_combinations": round(x["expected_combinations"], 4)}
            for x in rarefaction(n, counts.values(), (1, 2, 4, 8, 16, n))]


def example(r):
    return {"seed": r["seed"], "id": r["id"], "city": r["city"],
            "need": r["hypothesis"]["need"], "method": r["hypothesis"]["method"]}


def examples(rows):
    groups = defaultdict(list)
    for r in rows:
        if r["pair"] is not None:
            groups[r["pair"]].append(r)

    seen = set()
    different = []
    for need, method in groups:
        if need not in seen and len(different) < 10:
            different.append(example(groups[need, method][0]))
            seen.add(need)
    repeated = []
    for group in sorted(groups.values(), key=len, reverse=True)[:5]:
        if len(group) < 2:
            break
        first = group[0]
        other = next((r for r in group if r["literal"] != first["literal"]), group[1])
        repeated.append({"count": len(group), "worlds": len({r["seed"] for r in group}),
                         "texts": len({r["literal"] for r in group}),
                         "examples": [example(first), example(other)]})
    return {"different": different, "repeated": repeated}


def report(worlds, threshold, references=None):
    return summarize(worlds, classify(worlds, threshold), references)


def summarize(worlds, rows, references=None):
    structural = template_check(rows, references)
    notes = []
    if structural["unknown"]:
        notes.append("Часть строк вне проверяемых шаблонов. Их классы сходства проверьте вручную.")
    if any(structural[k] for k in ("unscored", "split_keys", "merged_clusters")):
        notes.append("Кластеры и проверяемые шаблоны разошлись. Проверьте расхождения перед выводами.")
    result = {
        "overall": metrics(rows), "sensitivity": sensitivity(rows),
        "world_sensitivity": world_sensitivity(rows, len(worlds)),
        "template_check": structural, "notes": notes, **examples(rows),
        "worlds": [{k: v for k, v in w.items() if k != "rows"}
                   for _, w in sorted(worlds.items())],
    }
    for key in ("seed", "people", "city", "track", "origin"):
        parts = defaultdict(list)
        for row in rows:
            parts[str(row[key])].append(row)
        if key == "seed":
            for seed in worlds:
                parts.setdefault(str(seed), [])
        result["by_" + key] = {name: metrics(group) for name, group in parts.items()}
    return result


def template_check(rows, references=None):
    """Сверка кластеров с проверяемыми ключами генератора, не семантический тест."""
    by_key, by_group = defaultdict(set), defaultdict(set)
    references = references if references is not None else catalogs()
    steps = known_steps()
    checked = unscored = catalog_verified = 0
    for r in rows:
        h = r["hypothesis"]
        step, sep, rest = h["method"].partition(". ")
        if r["origin"] == "catalog_match":
            record_id = verified_id(r, references)
            if record_id is None:
                continue
            catalog_verified += 1
            key = ("catalog", record_id)
        elif (r["origin"] == "offline_other" and step in steps and sep
              and PROTOCOL.fullmatch((". " + rest).casefold().replace("ё", "е"))):
            key = ("step", h["need"], step)
        else:
            continue
        if r["pair"] is None:
            unscored += 1
            continue
        checked += 1
        by_key[key].add(r["pair"])
        by_group[r["pair"]].add(key)
    return {
        "checked": checked, "unknown": len(rows) - checked - unscored, "unscored": unscored,
        "template_keys": len(by_key), "clusters": len(by_group), "catalog_verified": catalog_verified,
        "split_keys": sum(len(v) > 1 for v in by_key.values()),
        "merged_clusters": sum(len(v) > 1 for v in by_group.values()),
    }


def composition(a, b):
    """Смена содержимого при прежнем числе классов; обе версии в классах A."""
    def groups(rows, key):
        out = defaultdict(list)
        for r in rows:
            if r["pair"] is not None:
                out[key(r)].append(r)
        return out

    def change(a, b):
        common, union = a.keys() & b.keys(), a.keys() | b.keys()
        return {
            "shared": len(common), "only_before": len(a.keys() - b.keys()),
            "only_after": len(b.keys() - a.keys()), "jaccard": ratio(len(common), len(union)),
        }

    def samples(missing, other):
        unique = [rows for key, rows in missing.items() if key not in other]
        return [{**example(rows[0]), "proposals": len(rows),
                 "worlds": len({r["seed"] for r in rows})}
                for rows in sorted(unique, key=len, reverse=True)[:5]]

    p, q = groups(a, lambda r: r["pair"]), groups(b, lambda r: r["pair"])
    return {
        "pairs": {**change(p, q), "before_examples": samples(p, q),
                  "after_examples": samples(q, p)},
        "literal_pairs": change(groups(a, lambda r: r["literal"]), groups(b, lambda r: r["literal"])),
        "needs": change(groups(a, lambda r: r["pair"][0]), groups(b, lambda r: r["pair"][0])),
        "methods": change(groups(a, lambda r: r["pair"][1]), groups(b, lambda r: r["pair"][1])),
    }


def compare(a, b, threshold, references=None):
    def design(worlds):
        return {seed: (w["people"], w["weeks"], w["until"], w["pack"], w["initial"])
                for seed, w in worlds.items()}

    if not a or design(a) != design(b):
        raise ValueError("для сравнения нужны одинаковые непустые серии seed, население, "
                         "сроки, пакет и стартовое состояние")
    baseline = (Groups(threshold), Groups(threshold))
    a_rows = classify(a, threshold, baseline)
    for group in baseline:
        group.freeze()
    b_in_a = classify(b, threshold, baseline)
    before, after = summarize(a, a_rows, references), summarize(b, b_in_a, references)
    n = min(len(a_rows), len(b_in_a))
    sizes = [k for k in (10, 25, 50, 100, 200, n) if k <= n]
    volume = []
    for x, y in zip(sensitivity(a_rows, sizes), sensitivity(b_in_a, sizes), strict=True):
        p, q = x["expected_combinations"], y["expected_combinations"]
        volume.append({"n": x["n"], "before": p, "after": q, "delta": round(q - p, 4)})

    def delta(x, y):
        return {key: round(y[key] - val, 6) if val is not None and y[key] is not None else None
                for key, val in x.items()}

    catalog_changes = [s for s in sorted(a) if a[s]["catalog"] != b[s]["catalog"]]
    return {"before": before, "after": after,
            "composition": composition(a_rows, b_in_a), "matched_volume": volume,
            "catalog_changes": catalog_changes, "delta": delta(before["overall"], after["overall"]),
            "delta_by_seed": {s: delta(x, after["by_seed"][s]) for s, x in before["by_seed"].items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("--compare", type=Path, help="вторая серия на тех же начальных мирах")
    parser.add_argument("--catalog", type=Path, action="append", default=[],
                        help="дополнительный needs.jsonl для сверки источников другой версии")
    args = parser.parse_args()
    try:
        threshold, checks = validation()
        references = catalogs(args.catalog)
        worlds = load(args.sample)
        result = (compare(worlds, load(args.compare), threshold, references)
                  if args.compare else report(worlds, threshold, references))
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    result["analysis_revision"] = "idea-audit-analysis/v2"
    result["validation"] = checks
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
