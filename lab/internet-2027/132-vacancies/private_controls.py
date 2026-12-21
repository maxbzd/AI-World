"""Fast negative controls through CLI on a copy of an existing old world. No simulation or writes to the input."""
import argparse,hashlib,json,sqlite3,subprocess,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('cli',type=Path);p.add_argument('db',type=Path);p.add_argument('--out',type=Path);a=p.parse_args();binary=str(a.cli.resolve())
def copied(dst):
    with sqlite3.connect(f'file:{a.db.resolve()}?mode=ro',uri=True) as src,sqlite3.connect(dst) as out:src.backup(out)
def state(db):
    with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:
        rows=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
        meta=c.execute('select key,value from meta order by key').fetchall()
        return len(rows),hashlib.sha256(repr((rows,meta)).encode()).hexdigest()
def call(db,x,success=True):
    data=x if isinstance(x,str) else json.dumps(x,ensure_ascii=False)
    r=subprocess.run([binary,'vacancies','--db',str(db)],input=data,capture_output=True,text=True,timeout=12)
    if success:assert r.returncode==0,r.stderr;return json.loads(r.stdout)
    assert r.returncode and not r.stdout.strip(),(r.stdout,r.stderr)
    return r.stderr
with tempfile.TemporaryDirectory(prefix='132-private-controls-') as t:
    db=Path(t)/'old-world.db';other=Path(t)/'independent-copy.db';copied(db);copied(other);s=call(db,{'type':'enable'});s2=call(other,{'type':'enable'})
    residents=[r['id'] for r in s['people']];assert len(residents)>1
    r={'actor':residents[0],'revision':s['revision'],'scope':s['scope'],'id':'cv.negative.controls','op':{'type':'resume','summary':'Городские макеты\nОпыт проектирования','automatic':False}}
    def act(**patch):return {'type':'act','request':dict(r,**patch)}
    def refused(x,world=db):
        prev=state(world);err=call(world,x,False);assert prev==state(world);return err
    checks={
        'malformed_json':refused('{'),
        'over_byte_limit':refused(' '*16500),
        'invalid_actor':refused(act(actor=4294967295)),
        'reserved_autonomy_key':refused(act(id='sim.1.20160')),
        'hidden_control_character':refused(act(op=dict(r['op'],summary='резюме\u0007контроль'))),
        'wrong_world':refused(act(),other),
        'unrecognized_money_field':refused(act(op=dict(r['op'],cash=1000))),
    }
    n=state(db)[0];saved=call(db,act());assert state(db)[0]==n+1 and saved['event']==s['revision']+1
    again=call(db,act());assert again['repeated'] and again['event']==saved['event'] and state(db)[0]==n+1
    checks['same_key_changed_content']=refused(act(op=dict(r['op'],summary='Изменено без нового запроса')))
    checks['old_revision_new_key']=refused(act(id='new.key'))
    own=call(db,{'type':'view','actor':r['actor'],'scope':s['scope'],'site':'indeed'})
    spectator=call(db,{'type':'view','actor':residents[1],'scope':s['scope'],'site':'indeed'})
    assert own['resume'][0]==r['op']['summary'] and spectator['resume'] is None
    call(db,{'type':'disable'});checks['disabled_read']=refused({'type':'view','actor':r['actor'],'scope':s['scope'],'site':'indeed'})
    assert state(other)[0]==n
    result={'old_world_events':n,'accepted_new_receipts':1,'receipt':saved['event'],'invalid_requests_preserved_event_and_meta_digests':list(checks),'replay_idempotent':True,'own_multiline_resume_restored':True,'other_actor_cannot_read_cv':True,'touches_real_accounts':False}
    if a.out:a.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
