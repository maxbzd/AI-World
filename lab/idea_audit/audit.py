"""Аудит JSONL из core/examples/idea_audit.rs, только стандартная библиотека."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .similarity import evaluate, read_pairs, signature, similarity, tune
else:
    from similarity import evaluate, read_pairs, signature, similarity, tune

HORIZON = 26 * 7 * 24 * 60


def load(path):
    worlds = {}
    with path.open(encoding="utf-8-sig") as src:
        for line in src:
            if not line.strip():
                continue
            w = json.loads(line)
            if w["schema"] != "idea-audit/v1" or w["seed"] in worlds:
                raise ValueError("неверная схема либо повтор seed")
            projects = {p["id"]: p for p in w["rows"]}
            if len(projects) != len(w["rows"]):
                raise ValueError(f"повтор ID проекта в мире {w['seed']}")
            for i, row in projects.items():
                outcome = row["outcome"]
                pub, used = outcome["published_at"], outcome["first_used_at"]
                if (not 0 <= row["created"] <= w["until"]
                        or (pub is not None) != (outcome["stage"] == "published")
                        or (pub is not None and not row["created"] <= pub <= w["until"])
                        or outcome["users"] < 0 or (used is not None) != (outcome["users"] > 0)
                        or (used is not None and (pub is None or not pub <= used <= w["until"]))):
                    raise ValueError(f"несогласованные результаты {w['seed']}#{i}")
                parent = row["hypothesis"]["parent"]
                if parent is not None:
                    source = projects[parent]["outcome"]["published_at"] if parent in projects else None
                    if parent >= i or source is None or source > row["created"]:
                        raise ValueError(f"неверный предшественник {w['seed']}#{i}")
            worlds[w["seed"]] = w
    return worlds


class Groups:
    """Ближайший неподвижный представитель; не замыкаем цепочки A≈B≈C."""
    def __init__(self, threshold):
        self.threshold = threshold
        self.representatives = []
        self.labels = {}

    def assign(self, key):
        if key is None:
            return None
        if key not in self.labels:
            best, label = 0, len(self.representatives)
            for i, ref in enumerate(self.representatives):
                score = similarity(key, ref)
                if score >= self.threshold and score > best:
                    best, label = score, i
            if label == len(self.representatives):
                self.representatives.append(key)
            self.labels[key] = label
        return self.labels[key]


def known_motifs():
    # Замороженное соответствие шагов MockMind восьми приёмам. Только для
    # отдельного среза: ни заголовок, ни имя приёма не влияют на сходство.
    with Path(__file__).with_name("motifs.tsv").open(encoding="utf-8") as f:
        return {signature(row["action"])[:2]: row["motif"]
                for row in csv.DictReader(f, delimiter="\t")}


def classify(worlds, threshold):
    needs, methods = Groups(threshold), Groups(threshold)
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
                "motif": motifs.get(method[:2]) if method else None,
                **p, "seed": seed, "people": w["people"], "until": w["until"],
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


def sensitivity(rows):
    # Математическое ожидание числа разных сочетаний в k строках без
    # возвращения. Разметка фиксирована по всей серии, без переобучения.
    n = len(rows)
    counts = Counter(r["pair"] for r in rows if r["pair"] is not None)
    histogram = Counter(counts.values())
    result = []
    for k in sorted({10, 25, 50, 100, 200, n}):
        if 0 < k <= n:
            total = math.comb(n, k)
            unique = sum(m * (total - math.comb(n - count, k))
                         for count, m in histogram.items()) / total
            result.append({"n": k, "expected_combinations": round(unique, 4),
                           "expected_share": ratio(unique, k)})
    return result


def examples(rows):
    groups = defaultdict(list)
    for r in rows:
        if r["pair"] is not None:
            groups[r["pair"]].append(r)

    def sample(r):
        return {"seed": r["seed"], "id": r["id"], "city": r["city"],
                "need": r["hypothesis"]["need"], "method": r["hypothesis"]["method"]}

    seen = set()
    different = []
    for need, method in groups:
        if need not in seen and len(different) < 10:
            different.append(sample(groups[need, method][0]))
            seen.add(need)
    repeated = []
    for group in sorted(groups.values(), key=len, reverse=True)[:5]:
        if len(group) < 2:
            break
        first = group[0]
        other = next((r for r in group if r["literal"] != first["literal"]), group[1])
        repeated.append({"count": len(group), "worlds": len({r["seed"] for r in group}),
                         "texts": len({r["literal"] for r in group}),
                         "examples": [sample(first), sample(other)]})
    return {"different": different, "repeated": repeated}


def report(worlds, threshold):
    rows = classify(worlds, threshold)
    result = {
        "overall": metrics(rows), "sensitivity": sensitivity(rows), **examples(rows),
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


def compare(a, b, threshold):
    def design(worlds):
        return {seed: (w["people"], w["weeks"], w["until"], w["pack"], w["initial"])
                for seed, w in worlds.items()}

    if not a or design(a) != design(b):
        raise ValueError("для сравнения нужны одинаковые непустые серии seed, население, "
                         "сроки, пакет и стартовое состояние")
    before, after = report(a, threshold), report(b, threshold)

    def delta(x, y):
        return {key: round(y[key] - val, 6) if val is not None and y[key] is not None else None
                for key, val in x.items()}

    return {"before": before, "after": after,
            "delta": delta(before["overall"], after["overall"]),
            "delta_by_seed": {s: delta(x, after["by_seed"][s]) for s, x in before["by_seed"].items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("--compare", type=Path, help="вторая серия на тех же начальных мирах")
    args = parser.parse_args()
    parts = read_pairs()
    threshold = tune(parts["dev"])
    try:
        worlds = load(args.sample)
        result = (compare(worlds, load(args.compare), threshold)
                  if args.compare else report(worlds, threshold))
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    result["validation"] = {"threshold": threshold,
                            **{k: evaluate(v, threshold) for k, v in parts.items()}}
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
