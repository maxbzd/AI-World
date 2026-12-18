"""Summarise raw lab output. Never infer success from an empty file."""
import argparse
import json
import statistics
from pathlib import Path


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def by_seed(path):
    items=rows(path)
    data={d["seed"]:d for d in items}
    assert data and len(data)==len(items),path
    return data


def case(row,off,cadence):
    assert row["seed"]==off["seed"]==cadence["seed"]
    assert row["control"]["sha256"]==cadence["visit"]["sha256"]
    assert row["control"]["before"]==row["visit"]["before"]==row["move"]["before"]
    assert row["visit"]["sha256"]==row["repeat"]["sha256"]
    assert row["visit"]["snapshots"]==row["repeat"]["snapshots"]
    out={"seed":row["seed"],"off_week":row["off"],"off_after_60d":off,
         "actors":row["visit"]["actors"],"repeat_equal":True,
         "same_control":cadence["visit"]==cadence["move"]}
    for label in ["control","visit","move","repeat"]:
        d=row[label]
        r=out[label]={k:d[k] for k in ["bytes","peak_kib","meets","rows","now","sha256"]}
        r.update(run_ms=round(d["run_ms"],3), intervention_ms=round(d["intervention_ms"],3))
        if label in ("visit","move"):
            snapshots=d["snapshots"]
            a=d["actors"]
            r.update(booking=d["receipt"],steps=d["boundaries"],
                     control_meets=cadence[label]["meets"],
                     districts=[s["district"] for s in snapshots],
                     retained=[s["retained"] and s["host_owns"] for s in snapshots],
                     arrived=snapshots[0]["district"]==a["to"],
                     exit_location_ok=snapshots[1]["district"]==a["from" if label=="visit" else "to"])
        if row["seed"] in (158001,158011) and label!="repeat":
            r.update(before=d["before"],trace=d["snapshots"])
    return out


def summary(data):
    out={"worlds":len(data),"off_week":sum(d["off_week"]["rows"] for d in data),
         "off_after_60d":sum(d["off_after_60d"]["rows"] for d in data),
         "matching_controls":sum(d["same_control"] for d in data)}
    for mode in ["control","visit","repeat","move"]:
        ms=[d[mode] for d in data]
        r=out[mode]={k:round(statistics.median(d[k] for d in ms),2)
                     for k in ("run_ms","peak_kib","bytes","intervention_ms")}
        r.update(rows=sum(s["rows"] for s in ms),meets=sum(s["meets"] for s in ms))
        if mode in ("visit","move"):
            r.update(right_district=sum(s["arrived"] and s["exit_location_ok"] for s in ms),
                     retained=sum(all(s["retained"][:2]) for s in ms),
                     control_meets=sum(s["control_meets"] for s in ms),
                     slower=sum(d[mode]["run_ms"]>d["control"]["run_ms"] for d in data))
    for label in ["stock","off"]:
        out[label]={k:round(statistics.median(d["off_after_60d"][label][k] for d in data),2)
                    for k in ("ms","peak_kib")}
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for opt in ["measure","off","cadence","owner"]:
        p.add_argument("--"+opt,type=Path,required=True)
    args=p.parse_args()
    header,*inputs=rows(args.measure)
    off=by_seed(args.off)
    cadence=by_seed(args.cadence)
    cli=by_seed(args.owner)
    assert {d["seed"] for d in inputs}==set(off)==set(cadence)
    assert len(inputs)==len(off) and set(cli)<=set(off)
    cases=[case(d,off[d["seed"]],cadence[d["seed"]]) for d in inputs]
    print(json.dumps(dict(header=header,summary=summary(cases),cli=list(cli.values()),cases=cases),
                     ensure_ascii=False,indent=2))
