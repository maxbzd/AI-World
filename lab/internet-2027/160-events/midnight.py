"""A split at midnight is a real save/reopen while the concert remains live."""
import argparse,collections,json,pathlib,subprocess,tempfile
p=argparse.ArgumentParser();p.add_argument('--game',type=pathlib.Path,required=True);p.add_argument('--seed',type=int,default=160080);o=p.parse_args();game=o.game.resolve()
def run(*args):return subprocess.check_output([game,*map(str,args)],text=True)
with tempfile.TemporaryDirectory() as tmp:
    db=pathlib.Path(tmp)/'night.db';run('new','--db',db,'--seed',o.seed,'--residents',48)
    def req(q):return json.loads(run('concert160','--db',db,'--json',json.dumps(q)))
    def view(a):return req(dict(type='view',actor=a))
    def act(a,kind,**kw):
        v=view(a);return req(dict(type='act',actor=a,world_id=v['world_id'],expected_revision=v['revision'],expected_now=v['now'],request_id='x'+str(v['revision']),op=dict(kind=kind,**kw)))
    groups=collections.defaultdict(list)
    for r in view(0)['people']:groups[r['city'],r['district']].append(r['id'])
    h,s,b=max(groups.values(),key=len)[:3];act(h,'enable');act(h,'publish',title='Ночная смена сцены',venue='Зал',service='Ticketmaster',artist=s,start=1425,minutes=45,capacity=1,price_minor=997,work=None);act(s,'confirm_set',concert=1);act(b,'buy',concert=1);act(b,'plan',concert=1)
    run('run','--db',db,'--mind','mock','--parallel','0','--days',1);v=view(b);snap=v['concerts'][0];assert v['now']==1440 and snap['phase']=='live' and snap['own']['seat']=='inside' and snap['attended']==0,snap;assert view(h)['concerts'][0]['reserve_minor']==997
    run('run','--db',db,'--mind','mock','--parallel','0','--days',1);r=view(b)['concerts'][0];assert r['phase']=='finished' and r['attended']==1 and view(s)['concerts'][0]['income_minor']==498 and view(h)['concerts'][0]['income_minor']==499,r
    import sqlite3
    with sqlite3.connect(db) as cx:
        events=cx.execute("select t,subject,json_extract(payload,'$.actions[0].minutes') from events where kind='action_resolved' and json_extract(payload,'$.intent')='Концерт' order by subject").fetchall()
    assert sorted(events)==sorted([(1425,i,45) for i in (h,s,b)])
    print(json.dumps(dict(seed=o.seed,registered_at=0,start=1425,stop=1440,reserve_at_restart=997,attendance_at_restart=0,logical_end=1470,host_income=499,artist_income=498,final_attendance=1,canonical_minutes=events)))
