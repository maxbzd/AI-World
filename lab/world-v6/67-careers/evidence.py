"""Compact audit table and representative complete traces; values in kopecks."""
import csv
import json
import sys
from collections import defaultdict

rows=[json.loads(s) for s in sys.stdin]
if sys.argv[1]=="table":
    out=csv.writer(sys.stdout,lineterminator="\n")
    out.writerow(("seed","mode","initial","cohort","attempted","examples","paid_people","kept_job","switched",
                  "held","paid","returned","remaining","weekly","over","career","over_career","state","log"))
    for r in rows:
        n=set(r["cohort"])
        out.writerow((r["seed"],r["mode"],r["initial"],len(n),len(n.intersection(r["active"])),
                      len(n.intersection(r["portfolio"])),len(n.intersection(map(int,r["paid_minor"]))),
                      len(n.intersection(r["kept"])),len(n.intersection(r["switched"])),
                      *r["escrow"],*r["weekly"],*r["steps"],r["state"],r["log"]))
elif sys.argv[1]=="traces":
    groups=defaultdict(list)
    chosen={}
    for r in rows:
        for e in r["trace"]:
            key=(r["seed"],e["order"])
            groups[key].append(e)
            if e["action"] not in ("pay","refund"):
                continue
            kind="accepted" if e["action"]=="pay" else "refund_after_delivery" if any(
                op["action"]=="deliver" for op in groups[key]) else "early_refund"
            chosen.setdefault(kind,dict(seed=key[0],entries=groups[key]))
    print(json.dumps(chosen,ensure_ascii=False,indent=2))
else:
    sys.exit("table | traces")
