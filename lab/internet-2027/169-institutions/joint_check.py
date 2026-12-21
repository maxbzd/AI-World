"""True three-way smoke on a fresh local simulated world; no account, gateway or outside service."""
import os, pathlib, tempfile, subprocess as sp, json, sqlite3, sys
B=pathlib.Path(sys.argv[1]).resolve();env=dict(os.environ,AIWORLD_INSTITUTIONS='open',AIWORLD_MODERATION='1')
def run(*args,obj=None):
 r=sp.run(list(map(str,args)),text=True,input=None if obj is None else json.dumps(obj),capture_output=True,env=env)
 assert not r.returncode,(args,r.stderr[-4096:])
 return r.stdout.strip()
def call(*args,obj=None):return json.loads(run(*args,obj=obj))
with tempfile.TemporaryDirectory(prefix='aiw169-three-') as d:
 db=pathlib.Path(d)/'world.db';game=B/'aiworld';mod=B/'aiworld-moderation';charter=B/'examples/charter169'
 run(charter,'prepare','--db',db,'--seed',16991)
 m=call(mod,'--db',db);base=m['revision'];wid=m['world_id']
 view=lambda actor,query:call(mod,'--db',db,'--resident',actor,obj={'world_id':wid,'query':query})['data']
 club=view(2,{'kind':'clubs'})['clubs'][0];assert club['chair']==2 and club['group']==1 and set(club['members'])=={1,2,3,4},club
 votes=call(charter,'inspect','--db',db,'--resident',2)['club_charters'][0];assert votes['yes']==2
 def nomination(who):
  st=call(mod,'--db',db)
  req=dict(world_id=wid,actor=who,group=1,request_id='qa169-nominate'+str(who),expected_revision=st['revision'],expected_minute=st['at_minute'],action={'kind':'nominate','moderators':[3,4],'policy':'cited_welcome'})
  return call(mod,'--db',db,'--resident',who,'--intervene',obj=req)
 assert not nomination(1)['accepted']; receipt=nomination(2); assert receipt['accepted'],receipt
 local=lambda command,actor=0,obj=None:call(game,'groups','--db',db,'--actor',actor,command,obj=obj)
 local('on');l=local('view')
 req={'world':l['world'],'revision':l['revision'],'actor':1,'key':'qa169-separate-space','action':{'op':'found','surface':'vk','name':'Площадка №121','topic':'repair'}}
 r=local('act',obj=req);assert r['accepted'] and r['event']>1
 # The two directories are intentionally different namespaces; never match equal numbers or names.
 assert view(2,{'kind':'clubs'})['clubs'][0]['chair']==2
 assert r['event'] not in [c['group'] for c in view(1,{'kind':'clubs'})['clubs']]
 rerun=local('act',obj=req);assert rerun['event']==r['event'] and rerun['replayed']
 check=call(charter,'inspect','--db',db,'--resident',2)['club_charters'][0];assert check==votes
 with sqlite3.connect(db) as conn: rows=conn.execute('select kind,count(*) from events group by kind').fetchall()
 print(json.dumps({'old_chair_nomination_rejected':True,'delegated_chair_visible_and_authorized_in_166':True,'moderation_receipt':receipt,'local121_receipt':r['event'],'local121_replayed':True,'unchanged_charter_tally':check,'journal_counts':dict(rows)},sort_keys=True,ensure_ascii=False))
