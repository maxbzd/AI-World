"""Real published game-work -> private store page (no sale; does not expose the title publicly)."""
import json, os, pathlib, sqlite3, subprocess, sys
from contextlib import closing
if not __debug__: raise SystemExit("assertions required")
tool,db=map(pathlib.Path,sys.argv[1:])
def call(a,mode,body=None):
    p=subprocess.run([tool.resolve(),'--db',db,'--actor',str(a),*mode],env={**os.environ,'AIWORLD_SERVICES':'1'},
        input=json.dumps(body),capture_output=True,text=True);assert p.returncode==0,p.stderr;return json.loads(p.stdout)
def desk(a):return call(a,['desk'])
def put(a,**op):
    d=desk(a);return call(a,['god','--confirm'],dict(request_id='release'+str(d['revision']),actor=a,world_id=d['world_id'],expected_revision=d['revision'],expected_minute=d['now'],op=op))['event']
with closing(sqlite3.connect(db)) as c:
    facts=[(s,t,json.loads(p)) for s,t,p in c.execute("select seq,t,payload from events where kind='work_monthly' order by seq") if json.loads(p)['finished_quality'] is not None]
    games={(id,x['work']['id']) for (p,) in c.execute("select payload from events where kind='action_resolved'") for a in json.loads(p)['actions'] for id,x in a['effects'] if x['type']=='start_work' and x['work']['kind']=='game'}
for seq,t,e in facts:
    a=e['id'];item={'kind':'work','work':e['work'],'published':t}
    if (a,e['work']) in games and item in desk(a)['sources']:break
else: raise AssertionError('no eligible released game')
b=2 if a!=2 else 1
source=put(a,op='endpoint',label='Личная студия');store=put(b,op='endpoint',label='Магазин')
o=put(a,op='object',endpoint=source,source=item,share=True)
l=put(a,op='link',spec={'from':source,'to':store,'input':'release','output':'page'})
put(b,op='consent',link=l,version=1,accept=True);put(a,op='permit',root=o,to=store,allow=True)
dest=put(a,op='deliver',link=l,version=1,object=o);card=next(c for c in desk(b)['cards'] if c['id']==dest)
assert card['kind']=='page' and card['minute']==t
put(a,op='close',object=o);assert not any(c['id']==dest for c in desk(b)['cards'])
print(json.dumps(dict(engine_release=seq,actor=a,work=e['work'],source=o,route=l,page=card,closed=True),ensure_ascii=False))
