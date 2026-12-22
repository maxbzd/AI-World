"""Run actual offline R6 CLI on disposable worlds, including failures and reopened copies."""
import argparse, collections, hashlib, json, pathlib, sqlite3, subprocess, tempfile, time
P=pathlib.Path
args=argparse.ArgumentParser()
args.add_argument("binary");args.add_argument("--seed",type=int,default=17701);args.add_argument("--residents",type=int,default=14)
args.add_argument("--output");a=args.parse_args()
binary=str(P(a.binary).resolve());pack=str(P('data/world/kyiv-2019').resolve())
def cmd(*args,ok=True):
    p=subprocess.run([binary,*map(str,args)],capture_output=True,text=True)
    if (p.returncode==0)!=ok:raise RuntimeError((args,p.returncode,p.stderr[-2000:],p.stdout[-500:]))
    return p.stdout if ok else p.stderr.strip()
def digest(path):
    d=hashlib.sha256()
    with P(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):d.update(block)
    return d.hexdigest()
def scan(db):
    d=hashlib.sha256(); ctr=collections.Counter(); topics=collections.Counter()
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as c:
        now=int(c.execute("select value from meta where key='now'").fetchone()[0])
        for seq,t,k,raw in c.execute('select seq,t,kind,payload from events order by seq'):
            d.update(json.dumps([seq,t,k,raw],ensure_ascii=False).encode())
            e=json.loads(raw);ctr['events']+=1
            if k in ['payday','living_costs','bank_monthly','child_costs','study_monthly','creator_income','digital_window']:topics[k]+=1
            if k=='creator_income':ctr['sponsor_minor']+=e['amount_minor']
            for action in e.get('actions',[]):
                if action.get('ok'):ctr['successful_minutes']+=action['minutes']
                if 'правилам развилки' in action.get('note',''):ctr['denied_policy']+=1
                for who,eff in action.get('effects',[]):
                    if eff['type']=='post':
                        ctr['posts']+=1;ctr['channel_'+str(action.get('digital_service','stock'))]+=1
                    if eff['type']=='cash' and any(v['type']=='post' for _,v in action['effects']):
                        ctr['post_cost_minor']-=eff['amount']
    return {'minute':now,'counts':dict(ctr),'obligations_and_controls':dict(topics),'journal_sha256':d.hexdigest()}
rule=dict(service='public',open=False,city=None,days=30,fee_minor=0,ads=False,retention_days=21,recommendation_pct=100)
with tempfile.TemporaryDirectory(prefix='aiworld-177-check-') as d:
    root=P(d); source=root/'source.db'; q=root/'rule.json'; q.write_text(json.dumps(rule))
    cmd('new','--db',source,'--seed',a.seed,'--residents',a.residents,'--pack',pack); before=digest(source)
    def base():return ('digital-fork','--db',source,'--rule',q)
    def preview():return json.loads(cmd(*base()))
    initial=preview(); city='kyiv' if 'kyiv' in initial['cities'] else initial['cities'][0]
    cases=[('control',None),('city',{**rule,'city':city}),('major',rule),('free',{**rule,'service':'independent','open':True,'days':90,'ads':True}),('fee',{**rule,'open':True,'fee_minor':300,'retention_days':0,'recommendation_pct':0}),('repeat',rule)]
    results={}; failures={}
    for name,p in cases:
        if p is None: db=root/'control.db';cmd('fork','--db',source,'--out',db,'--pack',pack)
        else:
            q.write_text(json.dumps(p));b=preview(); dest=root/name; cmd(*base(),'--expected',b['token'],'--out-dir',dest); db=dest/'world.db'
            assert b['minute']==0 and b['revision']==a.residents+1 and b['end']==p['days']*1440
            if name=='major':
                h=digest(db);failures['repeat_output']=cmd(*base(),'--expected',b['token'],'--out-dir',dest,ok=False);assert digest(db)==h
                q.write_text(json.dumps({**p,'days':31}));failures['stale_rule']=cmd(*base(),'--expected',b['token'],'--out-dir',root/'stale',ok=False);assert not (root/'stale').exists()
        previous=0;frames=[]
        for day in [1,7,30,90]:
            start=time.perf_counter()
            cmd('run','--db',db,'--days',day-previous,'--pack',pack,'--parallel',0,'--mind','mock');m=scan(db)
            assert m['minute']==day*1440
            m['day']=day;m['elapsed_s']=round(time.perf_counter()-start,4);frames.append(m);previous=day
        results[name]=frames
    q.write_text(json.dumps({**rule,'city':'nonexistent'}));failures['unknown_city']=cmd(*base(),ok=False)
    q.write_text(json.dumps({**rule,'days':0}));failures['zero_duration']=cmd(*base(),ok=False)
    assert results['major'][2]['counts'].get('posts',0)==0
    assert results['major'][2]['counts'].get('denied_policy',0)>0
    assert results['control'][2]['counts'].get('posts',0)>0
    assert results['major'][3]['counts'].get('posts',0)>0,'no post after reopening'
    assert results['free'][3]['counts'].get('channel_independent',0)>0
    assert results['fee'][2]['counts'].get('post_cost_minor',0)==300*results['fee'][2]['counts'].get('posts',0)>0
    assert [x['journal_sha256'] for x in results['major']]==[x['journal_sha256'] for x in results['repeat']]
    assert before==digest(source)
    result=dict(seed=a.seed,residents=a.residents,source_sha256=before,source_unchanged=True,cli_sha256=digest(binary),city=city,worlds=results,failures=failures)
    out=json.dumps(result,ensure_ascii=False,indent=2); print(out) if not a.output else P(a.output).write_text(out+'\n')
