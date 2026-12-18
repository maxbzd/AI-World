"""Paired real SQLite journals. Fixtures only create the starting market, NEVER growth outcomes."""
import argparse, contextlib, hashlib, json, os, resource, sqlite3, subprocess, tempfile, time
from pathlib import Path
D=1440
def run(exe,*parts,body=None,ok=True,env=None):
    p=subprocess.run([str(exe),*map(str,parts)],text=True,input=None if body is None else json.dumps(body),capture_output=True,env=env)
    if (p.returncode==0)!=ok:raise AssertionError((parts,p.returncode,p.stderr[-900:]))
    return p.stdout if ok else p.stderr
def rows(db):
    with sqlite3.connect(db) as c:return list(c.execute("select seq,t,kind,subject,payload from events order by seq"))
def sig(db):
    h=hashlib.sha256()
    for seq,t,k,r,p in rows(db):
        e=json.loads(p)
        if k=="appstores_v1":e['record']['request']['world_id']='FILE'
        h.update(json.dumps([seq,t,k,r,e],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
    return h.hexdigest()
def cp(a,b):
    with sqlite3.connect(a) as x, sqlite3.connect(b) as y:x.backup(y)
def facts(db):
    rs=rows(db); actions=[a for _,_,k,_,v in rs if k=='action_resolved' for a in json.loads(v)['actions']]
    return dict(events=len(rs),ok=sum(a['ok'] for a in actions),minutes=sum(a['minutes'] for a in actions if a['ok']),meet=sum(a['ok'] and a['primitive']['kind']=='meet' for a in actions),storage=db.stat().st_size)
def seed_catalog(raw,store):
    with sqlite3.connect(raw) as c:
        now=int(c.execute("select value from meta where key='now'").fetchone()[0])
        def append(k,id,**fields):c.execute('insert into events(t,kind,subject,payload) values(?,?,?,?)',(now,k,id,json.dumps(dict(type=k,id=id,**fields),ensure_ascii=False)))
        for owner,title,q in [(1,'Мастерская без подписчиков',86),(2,'Районная записная книжка',68),(3,'Городская площадь',54)]:
            # Same numeric work ID on all publishers: aliases cannot collapse them.
            work=dict(id=151,title=title,kind='app',quality=0,months_left=1,published=None,income_minor=0)
            append('effects',owner,cause='assigned synthetic published software',effects=[[owner,dict(type='start_work',work=work)]])
            append('work_monthly',owner,work=151,income_minor=0,finished_quality=q)
        append('effects',2,cause='assigned experimental workplace',effects=[[2,dict(type='found_business',id=151,name='Районное бюро',archetype='software',pitch='Вымышленное приложение',fit=.6,capital_minor=100000,city='kyiv',district='podilskyi',target_staff=2,wage_minor=110000)], [4,dict(type='employ',business=151,wage_minor=110000)]])
    for owner,price in [(1,0),(2,500),(3,900)]:
        def native(actor,intent,approved):
            v=json.loads(run(store,'--db',raw,'view','--owner',owner,'--work',151,'--my',actor,env=ENV))
            q=dict(product=dict(owner=owner,work=151),actor=actor,request_id=f"setup-{v['revision']}",world_id=v['world_id'],snapshot=v['snapshot'],revision=v['revision'],now=v['now'],approved_minor=approved,intent=intent)
            out=json.loads(run(store,'--db',raw,'god','--actor',actor,'--confirm',body=q,env=ENV))
            assert out['reason']=='committed'
        native(owner,dict(kind='open_shop',price_minor=price),0)
        native(owner,dict(kind='publish_note',text='Тестовая памятка для вымышленных жителей.'),0)
        for who in ([] if owner==1 else [10] if owner==2 else [10,11,12,13]):
            native(who,dict(kind='open_web'),price)
def grow(db,exe,actor,policy,cmd,q=None,ok=True,env=None,cap=1000):
    args=['--db',db,cmd,'--actor',actor,'--max-minor',cap,'--policy',policy]
    if cmd=='apply':args+=['--confirm']
    out=run(exe,*args,body=q,ok=ok,env=env or ENV)
    return json.loads(out) if ok else out
ENV=dict(os.environ,AIWORLD_GROWTH='1',AIWORLD_APPSTORES='1')
def arm(args,root,start,tag,mode,debug):
    db=root/(tag+'.db');cp(start,db);last=0;trace=[];charged=0;opps=0;negative=0;w0=time.perf_counter()
    for day in (0,7,14,30,42,63):
        if day>last:run(args.game,'run','--db',db,'--days',day-last,'--mind','mock','--parallel',0)
        if mode:
            for actor in (4,5,6,7):
                opps+=1
                try:plan=grow(db,args.growth,actor,mode,'plan')
                except AssertionError as e:
                    if 'Недоступен вымышленный житель' in str(e):continue
                    raise
                q=plan['ticket']
                if q is None:continue
                if debug and not trace:
                    before=sig(db)
                    grow(db,args.growth,actor,mode,'apply',dict(q,approved_minor=q['approved_minor']+1),False)
                    grow(db,args.growth,actor,mode,'apply',dict(q,snapshot='f'*16),False)
                    grow(db,args.growth,actor,mode,'apply',dict(q,world_id='0'*16),False)
                    grow(db,args.growth,actor+1,mode,'apply',q,False)
                    grow(db,args.growth,actor,mode,'apply',dict(q,intent=dict(kind='install')),False)
                    grow(db,args.growth,actor,mode,'apply',q,False,dict(ENV,AIWORLD_GROWTH='0'))
                    assert sig(db)==before;negative+=6
                out=grow(db,args.growth,actor,mode,'apply',q);assert out['status']=='committed' and out['new_charge_minor']==q['approved_minor']
                paid=out['new_charge_minor'];charged+=paid
                if debug and not trace:
                    after=sig(db);retry=grow(db,args.growth,actor,mode,'apply',q);assert retry['status']=='already_committed' and retry['new_charge_minor']==0 and sig(db)==after;negative+=1
                    fork=root/('fork-'+tag+'.db');cp(db,fork);grow(fork,args.growth,actor,mode,'apply',q,False);negative+=1
                    assert grow(db,args.growth,actor,mode,'plan')['ticket'] is None;negative+=1
                trace.append(dict(day=day,actor=actor,publisher=q['product']['owner'],seq=out['event'],price=paid,factors=plan['factors']))
        last=day
    summ=json.loads(run(args.growth,'--db',db,'summary'))
    return dict(summary=summ,facts=facts(db),hash=sig(db),opportunities=opps,growth_charges=charged,negative=negative,trace=trace,elapsed_s=round(time.perf_counter()-w0,3))
def one(args,root,seed):
    source=root/'start.db';run(args.stock,'new','--db',source,'--residents',14,'--seed',seed);run(args.stock,'run','--db',source,'--days',7,'--mind','mock','--parallel',0)
    raw=facts(source)
    if args.control:
        ends=[]
        for name,exe in [('base',args.stock),('aa',args.stock),('off',args.game)]:
            branch=root/(name+'-ctrl.db');cp(source,branch);run(exe,'run','--db',branch,'--days',7,'--mind','mock','--parallel',0);ends.append((sig(branch),facts(branch)))
        assert ends[0]==ends[1]==ends[2]
    seed_catalog(source,args.store);start=json.loads(run(args.growth,'--db',source,'summary'))
    assert [p['reach'] for p in start['products']]==[0,1,4]
    out={'seed':seed,'base_week':raw}
    if args.control:out['unmanaged_base_aa_off']=ends[0]
    for tag,mode in [('off',None),('audience','audience'),('balanced','balanced')]+([('repeat','balanced')] if args.repeat else []):
        out[tag]=arm(args,root,source,tag,mode,debug=args.negative and tag=='balanced')
    if args.repeat:
        assert out['balanced']['hash']==out['repeat']['hash'] and out['balanced']['trace']==out['repeat']['trace']
    return out
def main():
    p=argparse.ArgumentParser()
    for k in ['stock','game','growth','store']:p.add_argument('--'+k,type=lambda s:Path(s).resolve(),required=True)
    p.add_argument('--start',type=int,required=True);p.add_argument('--worlds',type=int,default=1)
    for k in ['repeat','control','negative']:p.add_argument('--'+k,action='store_true')
    a=p.parse_args()
    for seed in range(a.start,a.start+a.worlds):
        with tempfile.TemporaryDirectory(prefix='growth151-') as root:
            out=one(a,Path(root),seed);out['max_child_rss_kib']=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            print(json.dumps(out,ensure_ascii=False,separators=(',',':')),flush=True)
if __name__=='__main__':main()
