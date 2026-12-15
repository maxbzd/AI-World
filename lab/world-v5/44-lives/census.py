"""Aggregate the unmodified, per-world JSON-lines probe. No names or biographies exported."""
import json
import sys
from statistics import mean

def stats(xs):
    return [round(v, 3) for v in (mean(xs), min(xs), max(xs))]

def summarize(rows):
    assert len(rows) == len({r["seed"] for r in rows}) == 120
    result = {}
    titles = set()
    for n, count in [(24,100),(120,20)]:
        group = [r for r in rows if r["n"] == n]
        assert len(group) == count
        jobs = set().union(*(set(r["titles"]) for r in group))
        titles.update(jobs)
        totals = {"titles": len(jobs)}
        for field in ("employee","independent","entrepreneur_label","student","pensioner","unoccupied","creative","custom","unclassified"):
            totals[field+"_pct"] = stats([100*r["counts"].get(field, 0)/n for r in group])
        for field in ("distinct_jobs","distinct_bios","distinct_goals","distinct_routines","owners"):
            totals[field] = stats([r[field] for r in group])
        totals["varied_of_repeated"] = [sum(r[k] for r in group) for k in ["varied_jobs","repeated_jobs"]]
        result[n] = totals
    result["missing"] = sorted(set(["Фотомодель","Подиумная модель","Автор канала","Стример","Актёр","Певец","Музыкант","Режиссёр сцены","Оператор линии","Специалист отдела закупок"]) - titles)
    return result

if __name__ == "__main__":
    summary = summarize([json.loads(line) for line in sys.stdin])
    print(json.dumps(summary, ensure_ascii=False, indent=1))
