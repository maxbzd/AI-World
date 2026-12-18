"""Aggregate predeclared seeds. Fail closed when a run is missing or mismatched."""
import json,statistics,sys
def summarize(lines,expected):
    rows=[json.loads(l) for l in lines if l.strip()]
    if sorted(r["seed"] for r in rows)!=sorted(expected): raise ValueError("wrong seeds or missing runs")
    modes=("base","aa","off","on","repeat"); keys=("events","successful_actions","action_minutes","meet_attempts","work_income")
    for r in rows:
        m=r["month"];p=r["owner"]
        assert p["known_unique"]==2 and p["delta_minor"]=={"1":24690,"2":-12345,"3":-12345}
        assert r["corrupt_or_wrong_file_rejected"]==8
        assert m["base"]["digest"]==m["aa"]["digest"]==m["off"]["digest"] and m["on"]["digest"]==m["repeat"]["digest"]
        assert m["on"]["work_income"]==0 and m["base"]["work_income"]>=0
    sums={k:{key:sum(r["month"][k][key] for r in rows) for key in keys} for k in modes}
    med={k:{key:statistics.median(r["month"][k][key] for r in rows) for key in ("ms","peak_kib","db_bytes")} for k in modes}
    return {"seeds":sorted(expected),"sums":sums,"median":med,"initial_events":sum(r["old_week"]["events"] for r in rows),"faults":sum(r["corrupt_or_wrong_file_rejected"] for r in rows),"license_minor":sum(r["owner"]["per_product_actual_minor"] for r in rows),"naive_minor":sum(r["owner"]["per_frontend_counterfactual_minor"] for r in rows),"known_unique":sum(r["owner"]["known_unique"] for r in rows),"owner_ms_median":statistics.median(r["owner_ms"] for r in rows)}
if __name__=="__main__":
    print(json.dumps(summarize(sys.stdin,[int(x) for x in sys.argv[1:]]),ensure_ascii=False,indent=2))
