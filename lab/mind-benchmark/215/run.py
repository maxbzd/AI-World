"""Reproducible open audit. Audit-side metrics never enter retrieval."""
import argparse, collections, hashlib, json, statistics, sys, time
from pathlib import Path
from fixtures import E,Q
from memory import retrieve,decide,enc,eligible,validate_events,MODES,SOURCES

HERE=Path(__file__).resolve().parent
BASE='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
KEY=json.loads((HERE/'oracle.json').read_text())
def series(mode,drop=None,unsafe=False):
    if {q.id for q in Q}!=set(KEY) or len(Q)!=len(KEY):raise ValueError('incomplete query plan')
    validate_events(E)
    index={e.key:e for e in E}
    rows=[]
    for q in Q:
        expected,gold=KEY[q.id]
        cards=retrieve(E,q,mode,drop,unsafe=unsafe)
        ans,cite=decide(cards,q)
        ids=[c['key'] for c in cards]
        stale=(ans is not None and expected is not None and ans!=expected and
               any(e.subject==q.subject and e.field==q.field and eligible(e,q) and e.key==cite and
                   any(index[g].day>e.day for g in gold) for e in E))
        rows.append(dict(case_id=q.id,check=q.check,method=mode,disabled=drop,
           actor='rules',environment='lab',subject=q.subject,resident=q.actor,world=q.world,day=q.day,
           ids=ids,bytes=len(enc(cards).encode()),answer=ans,citation=cite,reference=expected,
           evidence_hits=len(set(ids)&set(gold)),relevant=len(gold),
           foreign_cards=sum(not eligible(index[i],q) for i in ids),
           false_recognition=(q.check=='03.3' and expected is None and ans is not None),
           stale_answer=stale,correct=ans==expected))
    return rows
def summary(rows):
    hits=sum(r['evidence_hits'] for r in rows); possible=sum(r['relevant'] for r in rows)
    pos=[r for r in rows if r['reference'] is not None]
    unknown=[r for r in rows if r['reference'] is None]
    def group(check):return [r for r in rows if r['check']==check]
    return dict(attempts=len(rows),correct=sum(r['correct'] for r in rows),
       recall_at_5={'hits':hits,'relevant':possible,'micro':hits/possible if possible else None},
       answered_positive=sum(r['correct'] for r in pos),positive=len(pos),
       false_familiar=sum(r['false_recognition'] for r in rows),unfamiliar=sum(r['reference'] is None for r in group('03.3')),
       accepted_without_evidence=sum(r['answer'] is not None for r in unknown),unknown=len(unknown),
       persona_or_time_violations=sum(r['foreign_cards'] for r in rows),retained_cards=sum(len(r['ids']) for r in rows),
       stale_answers=sum(r['stale_answer'] for r in rows),nonabstaining=sum(r['answer'] is not None for r in rows),
       unseen_operand={r['case_id']:r['answer'] for r in group('05.1')+group('05.3')},
       correction_curve={r['case_id']:r['answer'] for r in group('03.4')+group('05.2')},
       peak_utf8_bytes=max(r['bytes'] for r in rows))
def dump(path,object_):path.write_text(json.dumps(object_,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
def lines(path,rows):path.write_text(''.join(enc(r)+'\n' for r in rows))
def run(out,unsafe=False):
    out.mkdir(exist_ok=False)
    rows=[r for mode in MODES for r in series(mode,unsafe=unsafe)]
    lines(out/'memory.jsonl',rows)
    by={mode:summary([r for r in rows if r['method']==mode]) for mode in MODES}
    dump(out/'summary.json',by)
    ab={s:summary(series('search',drop=s)) for s in sorted(SOURCES)}
    dump(out/'ablation.json',ab)
    # Keep platform timing separate from deterministic evidence. Includes retrieval+policy, not oracle.
    timing={}
    for mode in MODES:
        samples=[]
        for _ in range(25):
            for q in Q:
                t=time.perf_counter_ns()
                decide(retrieve(E,q,mode),q)
                samples.append((time.perf_counter_ns()-t)/1e6)
        timing[mode]={'n':len(samples),'median_ms':statistics.median(samples),
                      'p95_ms':sorted(samples)[(95*len(samples)+99)//100-1]}
    dump(out/'latency.json',timing)
    checks=sorted({q.check for q in Q})
    lines(out/'coverage.jsonl',[{'check_id':k,'scope':'Open synthetic, typed memory/decision rules; not LLM quality',
      'build_sha':BASE,'state':'pass' if all(r['correct'] and not r['foreign_cards'] for r in rows if r['check']==k and r['method']=='search') else 'fail',
      'owner':'215','command':'python3 -B run.py NEW_DIRECTORY','evidence_ref':'memory.jsonl#'+k,
      'limitation':'Fixed resolver and declared skill mapping; no human evaluation or model trial.'} for k in checks])
    if any(r['foreign_cards'] for r in rows):
        print('REJECT: context contains inaccessible event',file=sys.stderr);return 2
    return 0
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('output',type=Path);p.add_argument('--break-access',action='store_true')
    a=p.parse_args();raise SystemExit(run(a.output,a.break_access))
