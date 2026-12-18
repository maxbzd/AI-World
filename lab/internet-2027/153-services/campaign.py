"""Run from the repo root on disposable local synthetic files. Standard library only."""
import argparse, concurrent.futures, sys, hashlib, json, os, pathlib, shutil, sqlite3, subprocess, tempfile, time
from contextlib import closing

if not __debug__:
    raise SystemExit("Assertions must be enabled")
parser=argparse.ArgumentParser()
for o in ['stock','engine','services']: parser.add_argument('--'+o,required=True,type=pathlib.Path)
parser.add_argument('--seeds',nargs='+',type=int,default=[153001,153002])
args=parser.parse_args()
def call(exe,argv,body=None,on=True):
    p=subprocess.run([str(exe.resolve()),*map(str,argv)],input=json.dumps(body,ensure_ascii=False) if body is not None else None,
        capture_output=True,text=True,env={**os.environ,'AIWORLD_SERVICES':'1' if on else '0'})
    return p
def good(p):
    assert p.returncode==0,(p.stdout[-500:],p.stderr[-800:]);return p.stdout
def read(db):
    with closing(sqlite3.connect(db)) as c:return c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
def digest(rows):
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def metrics(rows):
    a=[json.loads(e[-1]) for e in rows if e[2]=='action_resolved']
    return dict(count=len(rows),actions=len(a),meet=sum(z['ok'] and z['primitive']['kind']=='meet' for e in a for z in e['actions']),
        ordinary_minutes=sum(z['minutes'] for e in a for z in e['actions'] if z['ok']),transfers=sum(e[2]=='service_transfer_v1' for e in rows))
def week(exe,db):
    start=time.perf_counter()
    with tempfile.TemporaryFile() as log:
        with subprocess.Popen([str(exe.resolve()),'run','--mind','mock','--db',str(db),'--days','7'],stdout=log,stderr=log) as p:
            _,status,usage=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
        if p.returncode:log.seek(0);raise RuntimeError(log.read().decode()[-1000:])
    return [round((time.perf_counter()-start)*1000,2),usage.ru_maxrss]
def setup(db):
    env=lambda actor,mode: ['--db',db,'--actor',actor,*mode]
    def desk(a):return json.loads(good(call(args.services,env(a,['desk']))))
    keys=iter(range(1000))
    def req(a,op):
        d=desk(a)
        return dict(world_id=d['world_id'],expected_revision=d['revision'],expected_minute=d['now'],request_id='test-'+str(next(keys)),actor=a,op=op)
    def send(a,b,yes=True):return call(args.services,env(a,['god']+(['--confirm'] if yes else [])),b)
    def put(a,op):return json.loads(good(send(a,req(a,op))))['event']
    neg=[]
    def no(a,op,want):
        n=len(read(db));p=send(a,req(a,op));assert p.returncode!=0 and want in p.stderr,(want,p.stderr);assert len(read(db))==n;neg.append(want)
    def deliver(l,o,v=1):return dict(op='deliver',link=l,version=v,object=o)
    def role(l,yes=True,v=1):return dict(op='consent',link=l,version=v,accept=yes)
    def grant(o,e,yes=True):return dict(op='permit',root=o,to=e,allow=yes)
    def specs(fr,to,k,v):return dict(spec={'from':fr,'to':to,'input':k,'output':v})
    def eid(a,name):return put(a,dict(op='endpoint',label=name))
    e1,e2,e3=eid(1,'Мастерская'),eid(2,'Календарь'),eid(3,'Доска района')
    s1=specs(e1,e2,'booking','calendar'); l1=put(1,dict(op='link',**s1))
    fact=dict(kind='appointment',title='Визит в мастерскую',minute=desk(1)['now']+4320)
    o=put(1,dict(op='object',endpoint=e1,source=fact,share=True));private=put(1,dict(op='object',endpoint=e1,source={**fact,'title':'закрыто'},share=False))
    no(1,grant(private,e2),'Unavailable')
    no(2,grant(o,e2),'Unavailable');no(1,deliver(l1,o),'NotAccepted')
    put(2,role(l1,False));no(1,deliver(l1,o),'NotAccepted')
    put(2,role(l1));no(1,deliver(l1,o),'NotPermitted')
    put(1,grant(o,e2));no(1,deliver(l1,private),'Unavailable')
    no(3,role(l1,False),'Unavailable');no(1,deliver(l1,o,2),'StaleOrRetired')
    cmd=req(1,deliver(l1,o)); ordinary=len(read(db))
    bad=send(1,{**cmd,'expected_minute':cmd['expected_minute']-1});assert bad.returncode!=0 and 'StaleRevision' in bad.stderr
    assert json.loads(good(send(1,cmd,False)))['status']=='Preview' and len(read(db))==ordinary
    with concurrent.futures.ThreadPoolExecutor(2) as pool: res=list(pool.map(lambda _:send(1,cmd),[0,1]))
    accepted=[json.loads(p.stdout) for p in res if p.returncode==0]
    assert sum(row['status']=='Applied' for row in accepted)==1 and len(read(db))==ordinary+1
    first=next(row['event'] for row in accepted if row['status']=='Applied')
    assert json.loads(good(send(1,cmd)))==dict(status='PreviouslyApplied',event=first,revision=first)
    assert send(1,{**cmd,'op':dict(op='retire',link=l1,version=1)}).returncode!=0
    no(1,deliver(l1,o),'AlreadyDelivered')
    assert desk(2)['cards']==[dict(id=first,endpoint=e2,kind='calendar',title=fact['title'],minute=fact['minute'])]
    assert desk(3)['cards']==[]
    s2=specs(e2,e3,'calendar','page'); l2=put(2,dict(op='link',**s2));put(3,role(l2))
    no(2,deliver(l2,first),'NotPermitted')
    put(1,grant(o,e3)); leaf=put(2,deliver(l2,first)); assert desk(3)['cards'][0]['id']==leaf
    cycle=put(2,dict(op='link',**specs(e2,e1,'calendar','page')));put(1,role(cycle));no(2,deliver(cycle,first),'CycleOrDepth')
    cached_title=desk(2)['cards'][0]['title']
    naive_copies=[cached_title,cached_title]  # comparison: copy each confirmed delivery including retry
    put(1,grant(o,e2,False));assert not desk(2)['cards'] and not desk(3)['cards']
    assert naive_copies==[fact['title']]*2 and cached_title==fact['title']  # copy-once also leaks after revoke
    put(1,grant(o,e2));assert not desk(2)['cards'] and not desk(3)['cards']
    fresh=put(1,deliver(l1,o));assert desk(2)['cards'][0]['id']==fresh
    put(2,role(l1,False));assert not desk(2)['cards'];put(2,role(l1));assert not desk(2)['cards']
    v2=put(1,dict(op='revise',link=l1,version=1,**s1));no(1,deliver(l1,o),'StaleOrRetired')
    hist=['history','--link',l1,'--version',1]
    assert json.loads(good(call(args.services,env(2,hist))))==dict(link=l1,version=1,source_event=l1,spec=s1['spec'],current=False)
    assert call(args.services,env(3,hist)).returncode!=0
    no(3,role(l1,False,1),'Unavailable');no(1,deliver(l1,o,2),'NotAccepted');put(2,role(l1,v=2));fresh2=put(1,deliver(l1,o,2))
    assert desk(2)['cards'][0]['id']==fresh2
    no(2,dict(op='close',object=o),'Unavailable');put(1,dict(op='close',object=o));assert not desk(2)['cards']
    no(1,deliver(l1,o,2),'Unavailable')
    no(1,dict(op='object',endpoint=e1,share=True,source=dict(kind='work',work=9999,published=0)),'Unavailable')
    put(1,dict(op='retire',link=l1,version=2));no(1,deliver(l1,o,2),'StaleOrRetired')
    orphan=req(1,dict(op='endpoint',label='Не применять')); p=call(args.services,env(1,['god','--confirm']),orphan,on=False)
    assert p.returncode and 'Disabled' in p.stderr
    other=str(db)+'.fork';shutil.copyfile(db,other);bad=call(args.services,['--db',other,'--actor','1','god','--confirm'],orphan)
    assert bad.returncode and 'WrongContext' in bad.stderr
    with closing(sqlite3.connect(other)) as c:
        seq,payload=c.execute("select seq,payload from events where kind='service_transfer_v1' order by seq limit 1").fetchone()
        v=json.loads(payload);v['record']['op']['label']='замена';c.execute('update events set payload=? where seq=?',(json.dumps(v),seq));c.commit()
    bad=call(args.services,['--db',other,'--actor',1,'desk']);assert bad.returncode!=0 and 'mismatch' in bad.stderr
    for sql in ("update events set subject=1 where seq=?", "update events set kind='god' where seq=?"):
        shutil.copyfile(db,other)
        with closing(sqlite3.connect(other)) as c:
            c.execute(sql,(e1,));c.commit()
        bad=call(args.services,['--db',other,'--actor',1,'desk']);assert bad.returncode and 'header mismatch' in bad.stderr
    return dict(naive_duplicate=len(naive_copies),cached_title_after_revoke=bool(cached_title),live_titles_after_revoke=0,rejections=len(neg),race_winners=sum(r['status']=='Applied' for r in accepted),refs=[o,l1,first,l2,leaf,v2,fresh2])
def run(seed):
    with tempfile.TemporaryDirectory(prefix='world153-') as td:
        root=pathlib.Path(td);base=root/'base.db';good(call(args.stock,['new','--db',base,'--seed',seed,'--residents',16]))
        rep,off,on,on2=(root/(k+'.db') for k in ('rep','off','on','on2'))
        for db in [rep,off,on,on2]:shutil.copyfile(base,db)
        times=[week(exe,db) for exe,db in [(args.stock,base),(args.stock,rep),(args.engine,off),(args.engine,on),(args.engine,on2)]]
        rows=read(base);assert rows==read(rep)==read(off)==read(on)==read(on2)
        original=read(on)
        crash=subprocess.run([sys.executable,'-c',"""import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1]);c.execute('begin immediate')
c.execute("insert into events(t,kind,payload) values (0,'service_transfer_v1','{}')")
os._exit(27)""",str(on)]);assert crash.returncode==27 and read(on)==original
        a=setup(on);b=setup(on2);assert a==b and read(on)==read(on2)
        week(args.stock,base); week(args.engine,off);week(args.engine,on);week(args.engine,on2)
        assert read(base)==read(off) and read(on)==read(on2)
        after=read(on); normal=[e[1:] for e in after if e[2]!='service_transfer_v1']
        return dict(seed=seed,week=metrics(rows),week2_off=metrics(read(off)),week2_on=metrics(after),
            same_ordinary_journal=(normal==[e[1:] for e in read(base)]),week_ms=[t[0] for t in times],week_rss_kib=[t[1] for t in times],
            bytes_before=off.stat().st_size,bytes_after=on.stat().st_size,**a)
for seed in args.seeds:print(json.dumps(run(seed),ensure_ascii=False),flush=True)
