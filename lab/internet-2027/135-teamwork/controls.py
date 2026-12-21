"""Counterfactuals, not R6 gameplay or estimates of naturally occurring behaviour."""
import json

def compare(cas,pin):
    versions=["v1"]; accepted=0; invalidated=False
    for base,value in [(0,"v2-A"),(0,"v2-B")]:
        if not cas or base==len(versions)-1:
            versions.append(value);accepted+=1
    pointer=0 if pin else len(versions)-1
    # Each policy receives precisely the same two edits of version 1 and one read.
    return {"two_competing_writes_committed":accepted,"lost_conflict_warning":accepted-1,
            "original_link_reads":versions[pointer]}
print(json.dumps({"mode":"counterfactuals; real candidate tested in acceptance.py",
                  "last_writer_live_link":compare(False,False),
                  "version_guard_live_link":compare(True,False),
                  "version_guard_pinned_link":compare(True,True)},indent=2))
