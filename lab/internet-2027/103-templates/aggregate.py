"""Condense the recorded comparisons. No database, downloads or optional modules."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys


def rows(path):
    records = [json.loads(s) for s in path.read_text().splitlines()]
    indexed = {int(r["seed"]): r for r in records}
    assert len(records)==len(indexed), "duplicate seed"
    return indexed


def report(values, sem, seeds):
    group = [values[i] for i in seeds]
    metrics = {}
    for cohort in ("first40", "peers"):
        policy = {}
        for k in "ABC":
            data = [v["scores"][k][cohort] for v in group]
            summary = {key:sum(r[key] for r in data)
                       for key in ("structure","text","title","comparisons","repeated_fragments","fragments")}
            summary["overlap"] = round(sum(r["word_overlap"] for r in data)/len(data),4)
            summary["phrases"] = sum(sem[i][k][cohort] for i in seeds)
            policy[k]=summary
        metrics[cohort]=policy
    fewer=all(metrics[c]["C"][k]<metrics[c]["B"][k]
              for c in ("first40","peers") for k in ("structure","text"))
    features = {k:sum((Counter(r["scores"][k]) for r in group),Counter()) for k in ("primary","language")}
    features.update({k:sum(r["scores"][k] for r in group) for k in ("mixed","cards")})
    resources = {k:dict(median_step_us=median(r[k]["step_us"] for r in group),
                        maximum_rss_kib=max(r[k]["max_rss_kib"] for r in group))
                 for k in ("baseline","candidate","joint")}
    resources.update({"median_ns":median(r["candidate"]["preview_ns"] for r in group),
                      "median_bytes":median(r["candidate"]["plan_bytes"] for r in group)})
    for row in group:
        assert row["candidate"]["exact_match"] and row["joint"]["pages"]==60
        assert row["joint"]["after_reload"]==61 and row["joint"]["builder_events"]==122
        assert row["joint"]["unchanged_events"]==sum(n for k,n in row["baseline"]["events"])
    return dict(seeds=seeds,duplicates=metrics,fewer=fewer,features=features,resources=resources,
                unchanged_events=sum(r["joint"]["unchanged_events"] for r in group))


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=3:
        raise SystemExit("give results and phrases JSONL files, without -O")
    values,sem=map(rows,map(Path,sys.argv[1:]))
    earlier=[103101,103102,103103]
    clean=[103201,103202]
    fresh=[103401,103402]
    assert set(values)==set(sem)=={103001,*earlier,*clean,*fresh}
    for seeds in ([103001],earlier,clean,fresh,earlier+clean,earlier+clean+fresh,sorted(values)):
        print(json.dumps(report(values,sem,seeds),separators=(",",":")))
