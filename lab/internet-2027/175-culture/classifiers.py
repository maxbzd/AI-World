"""Compare two shortcuts to the trace-supported parent-root practice on identical residents.
This is comparison against an operational case definition, not independent human ground truth.
"""
import collections,json,pathlib,sqlite3,sys
from recount import open_snapshot,scan
def classify(p):
    adoptions, roots = scan(p)
    expected={(a['actor'],a['founder']) for a in adoptions}
    db=open_snapshot(p)
    lex=collections.defaultdict(set);words=collections.defaultdict(set)
    enrolled=collections.defaultdict(set);met=set();prior=None
    for _,kind,row in db.execute('select seq,kind,payload from events order by seq'):
        e=json.loads(row)
        # Freeze predictors before the first experimental source/recipient contact.
        if prior is None and any(a.get('culture',{}).get('step')=='heard' and
             a['culture']['contact']['from'] in (1,4) and a['culture']['contact']['to'] in (2,5)
             for a in e.get('actions',[])):
            prior={(r,f):(bool(words[r]&lex[f]),bool(enrolled[r]&enrolled[f])) for r in (2,5,7) for f in (1,4)}
        for a in e.get('actions',[]):
            if not a['ok']: continue
            i=e['id'];m=a.get('culture',{})
            if m.get('step') in ('published','origin') and m['form']['founder'] in (1,4):
                f=m['form'];lex[f['founder']].add(f.get('saying',{'workshop':'Сначала своими руками','neighbour':'Делимся умением','lesson':'Покажи на примере'}[f['register']]))
            for who,d in a['effects']:
                if d['type'] in ('group_create','group_join'):enrolled[who].add(d['id'])
                elif d['type']=='group_leave':enrolled[who].discard(d['id'])
                elif d['type']=='post':words[who].add(d['text'])
        met.update((r,f) for r in (2,5,7) for f in (1,4) if enrolled[r]&enrolled[f])
    assert prior is not None, "missing experimental contact boundary";cases=[]
    for r in (2,5,7):
        for f in (1,4):
            cases.append(dict(resident=r,source=f,repeated=prior[r,f][0],shared_group=prior[r,f][1],group_any_time=(r,f) in met,trace_supported=(r,f) in expected))
    return cases
if __name__=='__main__':
    for q in sys.argv[1:]:
        p=pathlib.Path(q);print(json.dumps({'world':p.name,'pairs':classify(p)}))
