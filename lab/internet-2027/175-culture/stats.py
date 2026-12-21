"""Calculate reported measures from actual SQLite journals and matched forks; no model estimates."""
import collections,json,pathlib,statistics,sys
P=pathlib.Path(sys.argv[1])
worlds=[json.loads(line) for line in (P/"cohort.jsonl").read_text().splitlines()]
stories=[json.loads(line) for line in (P/("held.jsonl" if (P/"held.jsonl").exists() else "families.jsonl")).read_text().splitlines()]
def report(selected):
 out={}
 for k in ["stock","repeat","off","on","resume"]:
  counts=collections.Counter();tags=collections.Counter()
  for a in selected: counts.update(a[k]['counts']);tags.update(a[k]['tags'])
  out[k]={"counts":dict(counts),"tags":dict(tags),"median_ms":round(statistics.median(a[k]["elapsed_ms"] for a in selected),2),"median_rss_kib":statistics.median(a[k]["peak_rss_kib"] for a in selected)}
 return out
result={"pilot":report([r for r in worlds if r['seed']==175001]),"holdout":report([r for r in worlds if r['seed']!=175001]),"aaoff":sum(r['stock']['sha256']==r['repeat']['sha256']==r['off']['sha256'] for r in worlds),"reopen":sum(r['on']['sha256']==r['resume']['sha256'] for r in worlds),"stories":[]}
for w in stories:
 roots={f["root"] for f in w['origins']}
 adopted=[a for a in w['adoptions'] if a['root'] in roots]
 result["stories"].append(dict(seed=w['seed'],all=len(w['adoptions']),from_origins=len(adopted),after_death=sum(a['at']>w['founder_departure'] for a in adopted),relabeled=sum(a['old_meaning']!=a['new_meaning'] for a in adopted),controls=len(w['no_scheduled_contact_root_adoptions']),direct_kin=sum((a['actor'],a['founder']) in [(2,1),(5,4)] for a in adopted),minutes=sum(a['minutes'] for a in adopted),cash=sum(a['cash_delta'] for a in adopted)))
print(json.dumps(result,indent=2,ensure_ascii=False))
