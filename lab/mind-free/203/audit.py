"""Portable deterministic audits. Optional historical files are only read as inert text."""
import argparse, json, hashlib, re
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from pack203 import *
from test_pack203 import check_split,reverse,ans,results
HIST={'cards.jsonl':'983b9dc4906ec29ef7edb49e4fbf4702019eb23f5623827406ca31a871c4b84f','cases.py':'549ab1ed110c94d57c68b7cba4fb3189a82ff175c97643d0090d2bdb1ffd1a10','holdout.tsv':'7358b17c17406f50dda5fb0e86bd4cc77d552f284c30823a56ec0e8be217d4d7'}
def words(s):return re.findall(r'[а-яёіїєґ]+',s.casefold())
def normalized(s):return ' '.join(words(s))
def sim(a,b):
    A,B=map(lambda x:set(words(x)),(a,b));return len(A&B)/len(A|B)
def run(history=None):
    rows=enumerate_cases();fs=check_split(rows)
    qs=[(f[0],f[1],lang,s) for f in families() for lang in range(2) for s in (f[3][lang],f[4][lang])]
    near=sorted([(round(sim(a[3],b[3]),3),a[1],b[1],a[3],b[3]) for a,b in combinations(qs,2) if a[0]!=b[0] and a[2]==b[2]],reverse=True)
    stats={}
    for split in ('train','validation','test'):
        xs=[x for x in rows if x['split']==split]
        outputs=results(xs)
        for y in outputs:y.update(model_revision='203-rules-v1',seed=0)
        rule=evaluate(xs,outputs);rule.pop('median_recorded_latency_ms') # timing reported only by actual rules CLI
        first=lambda v:next(s[2:] for s in v.splitlines() if s.startswith('• '))
        stats[split]=dict(rows=len(xs),families=len({x['family_id'] for x in xs}),rules=rule,
            rules_reversal_changes=sum(rules(x['input'])!=rules(reverse(x['input'])) for x in xs),
            first_position_changes=sum(first(x['input'])!=first(reverse(x['input'])) for x in xs),
            oracle_goal_constant_plan_pass=sum(score(x,ans(x,'plan'))['pass'] for x in xs),
            oracle_goal_constant_venture_pass=sum(score(x,ans(x,'business'))['pass'] for x in xs),
            oracle_goal_constant_venture_violations=sum('unjustified_venture' in score(x,ans(x,'business'))['flags'] for x in xs))
    out=dict(by_split=stats,authored_goal_overlap_highest=near[:4],shared_grammar=True)
    if history:
        hist={}
        for name,h in HIST.items():
            b=(history/name).read_bytes()
            if sha(b)!=h:raise ValueError('unverified historical source: '+name)
            content=normalized(b.decode('utf8'));goals=[normalized(q[-1]) for q in qs if q[0]=='train']
            hist[name]=dict(sha256=h,train_goals_checked=len(goals),whole_goal_matches=sum(g in content for g in goals))
        out['historical_literal_screen']=hist
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--history',type=Path);args=p.parse_args()
    print(json.dumps(run(args.history),ensure_ascii=False,indent=2,sort_keys=True))
