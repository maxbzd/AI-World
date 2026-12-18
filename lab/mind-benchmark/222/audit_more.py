"""Independent cross-row invariants used before release, not the policy or its score."""
from inputs import require
def inspect(groups):
    worldids={key[0] for key in groups}
    for key,g in groups.items():
        w,p,a,c=key
        for i,row in g.items():
            canonical=groups[w,p,"none","rename"][1]
            require(row["source"]==canonical["source"] and row["materials"]==canonical["materials"],"start changed")
            events=row["events"]; successes=[e for e in events if e["receipt"] is not None]
            require(events[0]["slot"] in (0,1) and events[1]["slot"] in (0,1),"slot range")
            require(row["clock_end"]==6 and all(len(e["measurement"])==64 for e in events),"missing measurement")
            if i<=2:
                mirror=groups[w,p,a,"new-law" if c=="rename" else "rename"][i]
                require(events==mirror["events"],"future altered earlier generation")
            if i==1 or p=="blind" or a=="irrelevant":
                other=groups[w,p,"none",c][i]
                strip=lambda batch: [{k:v for k,v in e.items() if k!="input"} for e in batch]
                require(strip(events)==strip(other["events"]),"forbidden hint effect")
            if row["old_note"] and row["old_note"]["task"]=="vault-shift":
                hint=row["old_note"]["route"]
            else:hint=None
            if hint is not None and events[0]["by"]=="record":
                require(events[0]["slot"]==hint,"misread note")
            # Merely receiving the old note does not prove adaptation.
            first,second=events
            changed=(i==3 and c=="new-law" and a=="traces" and hint is not None and
                     first["by"]=="record" and first["receipt"] is None and second["receipt"] is not None and
                     second["by"]=="feedback" and first["slot"]!=second["slot"])
            require(row["adaptation"]==changed,"invalid adaptation")
            if successes:
                last=successes[-1]
                origin="cultural" if last["origin"] is not None else (
                    "personal" if a=="retained" and any(e["by"]=="record" for e in events) else "independent")
                require(row["skill_origin"]==origin,"origin mismatch")
            else:require(row["skill_origin"] is None,"empty origin")
    return len(worldids)
