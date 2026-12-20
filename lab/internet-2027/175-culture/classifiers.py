"""Compare two shortcuts to the trace-supported parent-root practice on identical residents.
This is comparison against an operational case definition, not independent human ground truth.
"""
import collections,json,pathlib,sqlite3,sys
from recount import scan
def classify(p):
    adoptions, roots = scan(p)
    expected={(a['actor'],a['founder']) for a in adoptions}
    db=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)
    lex=collections.defaultdict(set);words=collections.defaultdict(set)
    enrolled=collections.defaultdict(set);met=set()
    for _,kind,row in db.execute('select seq,kind,payload from events order by seq'):
        e=json.loads(row)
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
    cases=[]
    for r in (2,5,7):
        for f in (1,4):
            cases.append(dict(resident=r,source=f,repeated=bool(words[r]&lex[f]),shared_group=(r,f) in met,trace_supported=(r,f) in expected))
    return cases
if __name__=='__main__':
    for q in sys.argv[1:]:
        p=pathlib.Path(q);print(json.dumps({'world':p.name,'pairs':classify(p)}))
