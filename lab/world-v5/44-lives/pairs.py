"""Condense the deterministic comparison. Keep wall-clock times separate for replay."""
import json
import sys
from statistics import median

rows = [json.loads(line) for line in sys.stdin]
assert len(rows) == 12 and len({r['a']['seed'] for r in rows})==12
assert all(r['a']['seed']==r['b']['seed'] and r['matched'] for r in rows)
summary = {"pairs":len(rows),"identical_intents":sum(r['a']['decisions']==r['b']['decisions'] for r in rows)}
for side in ("a","b"):
    data=[r[side] for r in rows]
    summary[side]={k:round(sum(row[k] for row in data),2) for k in (
        "action_minutes","vocation_minutes","shift_minutes","refused_commands",
        "primary_net_uah","creator_uah","final_cash_uah","events")}
    summary[side].update(
        selected=sum(len(row["decisions"]) for row in data),
        stages=[sum(row["attempts"][j] for row in data) for j in range(3)],
        active=sum(bool(row["vocation_minutes"]) for row in data),
        changed_job=sum(row["initial"]!=row["last"] for row in data),
        median_run_ms=median(row["continuous_ms"] for row in data),
        median_resume_ms=median(row["with_reload_ms"] for row in data))
print(json.dumps(summary,ensure_ascii=False,indent=2))
