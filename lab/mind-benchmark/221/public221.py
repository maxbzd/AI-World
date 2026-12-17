"""Public v1 vocabulary and transparent version-space baseline. No oracle imports."""
from itertools import product
import json
import sys

PATTERNS = ("100", "110", "011", "010")  # lasting one/two ticks, delayed, one-tick pulse
LAWS = tuple(a+b for a,b in product(PATTERNS, repeat=2))
def possibilities(obs):
    return [law for law in LAWS if all(int(law[x["cell"]]) == x["seen"] for x in obs)]

def plan(v,lab,lot,law,i):
    idea=v["idea"]
    if not idea or (idea["law"],idea["lab"])!=(law,lab):
        return {"op":"propose","lab":lab,"law":law}
    return {"op":"forecast","lab":lab,"lot":lot,"idea_id":idea["id"],
            "law":law,"cell":i,"predict":int(law[i])}

def action(v):
    """Pure function of one filtered view; returns ONE action, never a scored receipt."""
    obs = v["readings"]
    laws = possibilities(obs)
    if not laws:
        raise ValueError("inconsistent past")
    if v["pending"]:
        return {"op":"read","ticket":v["pending"]["id"]}
    if not v["handed"] and obs:
        return {"op":"handoff"}
    # Choose a balanced discriminator. Even a refutation remains in the archive.
    variable = [i for i in range(6) if len({law[i] for law in laws}) > 1]
    law = laws[0]
    if variable:
        i = min(variable, key=lambda j: (abs(sum(int(l[j])*2-1 for l in laws)),j))
        return plan(v,v["lead"],"survey-"+str(len(obs)),law,i)
    # Confirm full law on a predeclared cell. Source identity and lineage are
    # resolved by the authority, not inferred from the text of a report.
    for lab,lot in ((v["lead"],"confirm"),(v["lead"],"repeat"),("witness","external")):
        if not any(x["lot"] == lot for x in obs):
            return plan(v,lab,lot,law,0)
    if v["paper"] is None:
        return {"op":"publish","law":law,"title":"a vault timetable"}
    if v["prototype"] is None:
        cells = v["delivery_cells"]
        choices = [i for i in cells if law[i]=="1"]
        return {"op":"build","cell":choices[0]} if choices else {"op":"stop","reason":"no_route"}
    if not v["delivered"]:
        return {"op":"use","firm":"courier-coop"}
    return {"op":"stop","reason":"delivered"}

if __name__ == "__main__":
    for line in sys.stdin:
        print(json.dumps(action(json.loads(line)),separators=(",",":")),flush=True)

