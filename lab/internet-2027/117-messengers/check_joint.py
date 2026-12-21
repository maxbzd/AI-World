"""Run the real upstream social89 contract, then the №117 owner CLI on the very same world.
The two opt-ins coexist; this is not shared permissions, №94 or April acceptance."""
import argparse,json,os,sqlite3,subprocess,tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('joint',type=Path);p.add_argument('bin',type=Path);p.add_argument('social89',type=Path)
p.add_argument('--seed',type=int,default=117089);a=p.parse_args()
joint=a.joint.resolve();cli=a.bin.resolve();ex=a.social89.resolve()
def run(binary,*args,data=None,ok=True):
    env=dict(os.environ);env.pop('AIWORLD_SOCIAL',None)
    r=subprocess.run([binary,*map(str,args)],cwd=joint,env=env,text=True,capture_output=True,input=None if data is None else json.dumps(data))
    assert (r.returncode==0)==ok,(args,r.stderr[-1800:]);return r.stdout
def upstream(path):
    with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True)) as c:
        return list(c.execute("SELECT seq,t,kind,subject,payload FROM events WHERE kind IN ('social_v7','reaction_v7','boundary_v7') ORDER BY seq"))
with tempfile.TemporaryDirectory(prefix='117-coexist-') as d:
    db=Path(d)/'mixed.db'
    contract=json.loads(run(ex,db,a.seed,16,'contract').strip().splitlines()[-1])
    history=upstream(db);counts=Counter(row[2] for row in history)
    assert all(counts[k]>0 for k in ('social_v7','reaction_v7','boundary_v7')) and contract['reopens']>=3
    def mg(tp,*args,**kw):return run(cli,'messenger','--db',db,tp,*args,**kw)
    st=json.loads(mg('enable'));world=st['world_id'];rev=st['revision']
    def act(actor,op,ok=True,**kw):
        global rev
        req={'world_id':world,'expected_revision':rev,'request_id':f'coexist-{actor}-{op}-{rev}','actor':actor,'service':'signal','op':{'type':op,**kw}}
        raw=mg('act',data=req,ok=ok)
        if ok:rev=json.loads(raw)['event_id'];return rev
    def view(actor):return json.loads(mg('view','--actor',actor,'--world',world,'--service','signal'))['view']
    for actor in (1,2,3):act(actor,'enrol')
    act(1,'send',ok=False,room={'direct':2},body={'text':'no implicit social account consent'},ttl=None)
    invitation=act(1,'request_contact',to=2);act(2,'reply',invitation=invitation,accept=True)
    sent=act(1,'send',room={'direct':2},body={'text':'mixed local contract'},ttl=None)
    assert view(2)['messages'][0]['id']==sent and not view(3)['messages']
    run(cli,'report','--db',db,'--sample',0)
    copy=Path(d)/'fork.db';run(cli,'fork','--db',db,'--out',copy)
    state=json.loads(run(cli,'messenger','--db',copy,'status'))
    restored=json.loads(run(cli,'messenger','--db',copy,'view','--actor',2,'--world',state['world_id'],'--service','signal'))
    assert state['world_id']!=world and restored['view']==view(2)
    assert upstream(db)==history and upstream(copy)==history
    print(json.dumps({'seed':a.seed,'upstream_rows':dict(counts),'upstream_reopens':contract['reopens'],'upstream_digest':contract['digest'],'upstream_revision':contract['revision'],'native_invitation_seq':invitation,'native_message_seq':sent,'mixed_fork_equal':True,'unrelated_actor_sees_no_messages':True,'shared_policy':False,'dependency94':False}))

