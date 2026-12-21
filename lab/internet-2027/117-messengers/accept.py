"""Owner entry point acceptance; no fixture writer, no real contacts or network.
Usage: python accept.py /path/to/aiworld [--stock /path/to/original] [--seed 117001]
"""
import argparse, json, sqlite3, subprocess, tempfile, time, hashlib, os
from pathlib import Path
from contextlib import closing

p=argparse.ArgumentParser();p.add_argument('bin',type=Path);p.add_argument('--stock',type=Path);p.add_argument('--seed',type=int,default=117001);opts=p.parse_args()
bin=str(opts.bin.resolve());stock=str((opts.stock or opts.bin).resolve()); root=Path(__file__).resolve().parents[3]
stats={'commands':0,'denials':0,'checks':0,'seed':opts.seed}
probes=[]
def probe(db, name, viewer, mid, observed, wanted):
    # Independent cheap designs on exactly the same native journal. Neither is the product.
    inv={}; groups={}; contacts=set(); messages={}
    for seq,_,kind,_,payload in rows(db):
        if kind!='messenger117':continue
        record=json.loads(payload)['record'];r=record['request'];actor=r['actor'];op=r['op'];t=op['type']
        if t in ('request_contact','invite'):inv[seq]=(actor,op['to'],op.get('group'))
        elif t=='create_group':groups[seq]={actor}
        elif t=='reply' and op['accept']:
            src,dst,g=inv[op['invitation']]
            if g is None:contacts.add(tuple(sorted((src,dst))))
            else:groups[g].add(dst)
        elif t=='refuse':contacts.discard(tuple(sorted((actor,op['person']))))
        elif t=='leave':groups[op['group']].discard(actor)
        elif t=='remove':groups[op['group']].discard(op['member'])
        elif t=='send':messages[seq]=(actor,op['room'],record['delivered'])
    src,room,dest=messages[mid];sticky=viewer==src or viewer in dest
    if 'group' in room:global_view=viewer in groups[room['group']]
    else:global_view=viewer in (src,room['direct']) and tuple(sorted((src,room['direct']))) in contacts
    actual=bool(observed);probes.append((name,wanted,actual,sticky,global_view));ck(actual==wanted,name)
def ck(c,why):
    stats['checks']+=1
    if not c:raise AssertionError(why)
def cli(*a,binary=bin,input=None,fail=False):
    r=subprocess.run([binary,*map(str,a)],input=None if input is None else json.dumps(input),text=True,capture_output=True,cwd=root)
    stats['commands']+=1
    if fail:
        ck(r.returncode!=0,('should refuse',a,r.stdout));stats['denials']+=1;return r.stderr
    if r.returncode:raise RuntimeError((a,r.stderr))
    return r.stdout
def state(db):return json.loads(cli('messenger','--db',db,'status'))
def rows(db):
    with closing(sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)) as c:
        return c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
def demo(db):
    serial=0
    starts=state(db);ck(starts['world_id'] is None and not starts['enabled'],'unmigrated')
    pre=rows(db);cli('messenger','--db',db,'view','--world','x','--actor','1','--service','signal',fail=True);ck(pre==rows(db),'disabled read')
    st=json.loads(cli('messenger','--db',db,'enable'));scope=st['world_id'];svc='whatsapp';m=[]
    def command(a,kind,fail=False,**kw):
        nonlocal serial;serial+=1;r={'world_id':scope,'request_id':'r'+str(serial),'expected_revision':state(db)['revision'],'actor':a,'service':svc,'op':{'type':kind,**kw}}
        return do(r,fail)
    def do(r,fail=False):
        before=state(db)['revision'];out=cli('messenger','--db',db,'act',input=r,fail=fail)
        if fail:ck(state(db)['revision']==before,'denial appended a row');return None
        result=json.loads(out);ck(result['revision']==result['event_id'] and result['accepted'],'receipt');return result['event_id']
    def view(a):
        return json.loads(cli('messenger','--db',db,'view','--world',scope,'--actor',a,'--service',svc))['view']
    def msg(a,id):return next((m for m in view(a)['messages'] if m['id']==id),None)
    for a in (1,2,3,4):command(a,'enrol')
    for other in (2,3,4):
        invite=command(1,'request_contact',to=other);command(other,'reply',invitation=invite,accept=True)
    g=command(1,'create_group',name='Local study circle')
    i2=command(1,'invite',group=g,to=2);i3=command(1,'invite',group=g,to=3);i4=command(1,'invite',group=g,to=4)
    command(2,'reply',invitation=i2,accept=False);ck(not view(2)['groups'],'refusal is not participation')
    command(1,'cancel',invitation=i4);command(4,'reply',invitation=i4,accept=True,fail=True)
    ck(not view(3)['groups'],'pending invitation is not membership');command(3,'reply',invitation=i3,accept=True)
    original=command(1,'send',room={'group':g},body={'text':'Only those present'},ttl=None)
    probe(db,'member-after-send',3,original,msg(3,original),True)
    probe(db,'declined-member',2,original,msg(2,original),False)
    probe(db,'cancelled-member',4,original,msg(4,original),False)
    i2b=command(1,'invite',group=g,to=2);command(2,'reply',invitation=i2b,accept=True);probe(db,'joined-after-send',2,original,msg(2,original),False)
    dm=command(1,'send',room={'direct':3},body={'text':'A privately sent note'},ttl=None)
    ck(msg(1,dm)['status']=='delivered' and msg(3,dm)['opened'] is False,'delivery != read')
    command(3,'receipts',enabled=False);command(3,'read',message=dm);command(3,'receipts',enabled=True)
    ck(msg(1,dm)['status']=='delivered','private read cannot become a receipt later')
    voice=command(1,'send',room={'direct':3},body={'voice':{'pcm_u8':[128,129,130,129]*40}},ttl=120)
    ck(len(msg(3,voice)['body']['voice']['pcm_u8'])==160,'real playable PCM payload')
    command(3,'read',message=voice);ck(msg(1,voice)['status']=='read','explicit public receipt while enabled')
    fwd=command(1,'send',room={'direct':3},body={'forward':original},ttl=None)
    ck(msg(3,fwd)['forwarded'] and msg(3,fwd)['body']['text']=='Only those present','forward resolves to authorized source')
    command(1,'send',room={'direct':2},body={'forward':original},ttl=None,fail=True)
    command(3,'leave',group=g);probe(db,'left-old-forward',3,fwd,msg(3,fwd),False);probe(db,'left-old-original',3,original,msg(3,original),False)
    again=command(1,'invite',group=g,to=3);command(3,'reply',invitation=again,accept=True);probe(db,'rejoined-old-forward',3,fwd,msg(3,fwd),False)
    r={'world_id':scope,'request_id':'repeat','expected_revision':state(db)['revision'],'actor':2,'service':svc,'op':{'type':'send','room':{'direct':1},'body':{'text':'once'},'ttl':None}}
    one=do(r);r2=json.loads(cli('messenger','--db',db,'act',input=r));ck(r2['repeated'] and r2['event_id']==one,'idempotent retry')
    do(dict(r,request_id='stale'),True);do(dict(r,actor=4,world_id='0'*32),True)
    do(dict(r,op={'type':'receipts','enabled':False}),True)
    svc='signal'
    for a in(1,3):command(a,'enrol')
    ck(view(1)['contacts']==[] and not view(1)['receipts'],'platform-specific contacts and defaults')
    command(1,'send',room={'direct':3},body={'text':'no consent'},ttl=None,fail=True)
    i=command(1,'request_contact',to=3);command(3,'reply',invitation=i,accept=True);sm=command(1,'send',room={'direct':3},body={'text':'signal only'},ttl=None)
    svc='whatsapp';command(3,'refuse',person=1);probe(db,'refused-old-dm',3,dm,msg(3,dm),False)
    svc='signal';probe(db,'other-service-still-live',3,sm,msg(3,sm),True)
    svc='viber'
    for a in(1,2):command(a,'enrol')
    vg=command(1,'create_group',name='Viber Local');i=command(1,'invite',group=vg,to=2);command(2,'reply',invitation=i,accept=True)
    command(2,'send',room={'group':vg},body={'text':'announcement'},ttl=None,fail=True)
    post=command(1,'send',room={'group':vg},body={'text':'local announcement'},ttl=None);ck(msg(2,post) is not None,'Viber owner posting')
    command(1,'remove',group=vg,member=2);ck(not msg(2,post),'revoked group recipient')
    # A cancelled command blocked before its write leaves no event or partial delivery.
    barrier={'world_id':scope,'request_id':'interrupted','expected_revision':state(db)['revision'],'actor':1,'service':svc,'op':{'type':'request_contact','to':2}}
    precrash=rows(db)
    with closing(sqlite3.connect(db)) as lock:
        lock.execute('BEGIN IMMEDIATE')
        cp=subprocess.Popen([bin,'messenger','--db',str(db),'act'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=root)
        cp.stdin.write(json.dumps(barrier).encode());cp.stdin.close();time.sleep(.15);cp.terminate();cp.wait(3)
        lock.rollback()
    ck(rows(db)==precrash,'cancellation cannot partially write')
    # Two competing owners send with the same displayed revision; only one may win.
    procs=[]
    for j in range(2):
        cmd=dict(barrier,request_id='race'+str(j));proc=subprocess.Popen([bin,'messenger','--db',str(db),'act'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=root)
        proc.stdin.write(json.dumps(cmd).encode());proc.stdin.close();procs.append(proc)
    wins=[pr.wait(10)==0 for pr in procs];ck(sum(wins)==1 and len(rows(db))==len(precrash)+1,'single winner under equal revision')
    snapshot=json.dumps(view(1),sort_keys=True);fork=db.parent/'fork.db';cli('fork','--db',db,'--out',fork)
    f=state(fork);ck(f['world_id']!=scope,'fork scope differs');cli('messenger','--db',fork,'view','--world',scope,'--actor',1,'--service',svc,fail=True)
    fv=json.loads(cli('messenger','--db',fork,'view','--world',f['world_id'],'--actor',1,'--service',svc))
    ck(json.dumps(fv['view'],sort_keys=True)==snapshot,'native fork replay')
    # An ordinary SQLite backup reopens the same world, not a new game branch.
    backup=db.parent/'restored.db'
    with closing(sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(backup)) as dst:src.backup(dst)
    ck(state(backup)==state(db) and rows(backup)==rows(db),'backup restore')
    restored=json.loads(cli('messenger','--db',backup,'view','--world',scope,'--actor',1,'--service',svc))['view']
    ck(json.dumps(restored,sort_keys=True)==snapshot,'restored reader agrees with original')
    cli('report','--db',backup,'--sample','0')
    # Isolated damaged backup only; no delivery/mutation may claim success on missing history.
    broken=db.parent/'incomplete.db'
    with closing(sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(broken)) as dst:src.backup(dst)
    with closing(sqlite3.connect(broken)) as dst:dst.execute('delete from events where seq=2');dst.commit()
    cli('messenger','--db',broken,'status',fail=True)
    cli('messenger','--db',broken,'view','--world',scope,'--actor',1,'--service',svc,fail=True)
    cli('report','--db',db,'--sample','0')
    cli('run','--db',db,'--days','2');svc='signal';ck(not msg(3,sm),'expiry uses real R6 clock')
    cli('messenger','--db',db,'disable');cli('messenger','--db',db,'view','--world',scope,'--actor',1,'--service',svc,fail=True)
    ck(not state(db)['enabled'],'disable');cli('messenger','--db',db,'enable');ck(not msg(3,sm),'expiry survives re-enable')
    evidence=rows(db);private=[row for row in evidence if row[2]=='messenger117'];return [(seq,t,json.loads(pay)['record']['request']['op']['type']) for seq,t,_,_,pay in private]
with tempfile.TemporaryDirectory(prefix='net117-') as tmp:
    d=Path(tmp);start=time.monotonic(); worlds=[]
    for mode in ('stock','off','a','b'):
        run_bin=stock if mode=='stock' else bin;path=d/mode;path.mkdir();db=path/'world.db'
        cli('new','--db',db,'--seed',opts.seed,'--residents','12',binary=run_bin)
        if mode in ('a','b'):worlds.append(demo(db))
        else:cli('run','--db',db,'--days','2',binary=run_bin);worlds.append(rows(db))
    ck(worlds[0]==worlds[1],'stock = untouched OFF, full event history');ck(worlds[2]==worlds[3],'repeated directed event sequence')
    # Compare the entire two intervention logs, excluding only random per-world opaque IDs
    # and which of two intentionally racing, semantically identical requests won.
    def canon(mode):
        result=[]
        for seq,t,kind,subject,payload in rows(d/mode/'world.db'):
            item=json.loads(payload)
            if kind=='messenger117':
                cmd=item['record']['request'];cmd['world_id']='<local-world>'
                if cmd['request_id'] in ('race0','race1'):cmd['request_id']='race-winner'
            result.append((seq,t,kind,subject,item))
        return result
    ck(canon('a')==canon('b'),'full repeated native journal after accounting for intentional scope differences')
    stats.update(stock_off_events=len(worlds[0]),private_receipts=len(worlds[2]),first_private=worlds[2][0],last_private=worlds[2][-1],elapsed_s=round(time.monotonic()-start,2))
    stats['controlled_access_comparison']={policy:{'decisions':len(probes)//2,'wrong':sum(row[idx]!=row[1] for row in probes[:len(probes)//2])} for idx,policy in [(2,'native_live_reference'),(3,'static_delivery_snapshot_model'),(4,'single_graph_current_membership_model')]}
    print(json.dumps(stats,sort_keys=True))

