import argparse,sys,tempfile
from pathlib import Path
from trace import *
from controls import fixtures
ROOT=Path(__file__).resolve().parent
def lines(path,rows):path.write_text("".join(canonical(row)+"\n" for row in rows),encoding="utf8")
def series(exe,pack,out,corrupt=False):
    out=Path(out);out.mkdir(exist_ok=False)
    rows=fixtures();traces=[]
    known=set() # only the two catalog policies below, not global novelty.
    byid={r["id"]:r for r in rows}
    for k in ("night-note","short"):known.add(structure(checked(byid[k]["proposal"])))
    with tempfile.TemporaryDirectory(prefix="worlds-",dir=out) as tmp:
        for case in rows:
            row=record(exe,pack,Path(tmp),case,22367,corrupt)
            verdict=row.get("reason",row["status"])
            if verdict!=case["expected"]:
                raise ValueError(f"{case['id']}: expected {case['expected']}, observed {verdict}")
            row["source"]="rules" if "facts" in case else "fixture"
            row["catalog_relation"]=("not_applicable" if row["causal_signature"] is None else
                "same_structure_as_open_reference" if row["causal_signature"] in known else "unlisted_structure")
            traces.append(row)
    lines(out/"skill-trace.jsonl",traces)
    coverage=[
      ("04.1","pass","partial","Prefix delivered; overspend blocked; no automatic rollback or follow-up measured."),
      ("04.2","pass","short-deadline","Declared lab time budget in primitive minutes; no calendar simulation."),
      ("04.3","pass","defer-expense","Question delivered; no claim price learned; known-expense exercises actual transfer."),
      ("04.4","pass","joint","Typed composition of an authored goal; no evidence of unscripted model intelligence."),
      ("25.1","inconclusive","rule-coordinate-nobus","One local rule substitutes a plan when no bus; month-long reuse unrun."),
      ("25.2","unimplemented","missing","No transport-to-housing causal chain in this adapter."),
      ("25.3","unrun","outreach","No one-year matched trajectory experiment."),
      ("25.4","unrun","joint","No succession of cohorts or removal of founder.")
    ]
    lines(out/"coverage.jsonl",[dict(check_id=k,scope="open local composition",build_sha=BASE,state=st,command="bash verify.sh REPO OUT",
        evidence_ref="skill-trace.jsonl:"+cid,owner="220",limitation=lim) for k,st,cid,lim in coverage])
    lines(out/"mechanic-gaps.jsonl",[{"id":"open_bus_route","observed":"unsupported before core call","evidence":"missing","limitation":"No registry of privately operated bus routes in this typed interface; not proof no similar mechanism exists in any branch."},
      {"id":"social_adoption_over_month","observed":"unrun","evidence":"rule-coordinate-nobus","limitation":"Messages and plans are not adoption or transport usage."},
      {"id":"long_horizon_counterfactual","observed":"unrun","evidence":"joint","limitation":"No 1y intervention, housing or 3-generation trial."}])
    summary={"cases":len(traces),"success":dict(Counter(t["status"] for t in traces)),"reasons":dict(Counter(t["reason"] for t in traces if "reason" in t)),
      "confirmed_events":sum(e["verdict"]=="confirmed" for t in traces for e in t["events"]),
      "completed_unique_shapes":len({t["causal_signature"] for t in traces if t["status"]=="confirmed_primitives"})}
    must(summary["completed_unique_shapes"]>=12,"insufficient_distinct_compositions")
    print(canonical(summary))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("exe");p.add_argument("pack");p.add_argument("out");p.add_argument("--corrupt",action="store_true")
    a=p.parse_args()
    try:series(a.exe,a.pack,a.out,a.corrupt)
    except (ValueError,AssertionError) as e:print(e,file=sys.stderr);sys.exit(2)
