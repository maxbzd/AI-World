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
    """Read the actual journal in replay order, resolving a resident's city at action time.

    The native Judge resolves a whole ActionResolved from its pre-event world; apply
    MoveCity deltas only afterwards, not between actions within that event.
    """
    d=hashlib.sha256(); ctr=collections.Counter(); topics=collections.Counter()
    home='kyiv'; places={}; real={}; digital_activity=[]; windows=[]
    def move_effects(effects):
        for who,eff in effects:
            if eff['type']=='move_city':
                assert who in places, f'unknown resident in city move: {who}'
                places[who]=eff['city']
    def fact(seq,t,actor,kind,channel,post=None):
        assert actor in places, f'unknown resident in digital action {seq}'
        return dict(seq=seq,minute=t,actor=actor,city=places[actor],real=real[actor],
                    kind=kind,channel=channel,post=post)
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as c:
        now=int(c.execute("select value from meta where key='now'").fetchone()[0])
        for seq,t,k,raw in c.execute('select seq,t,kind,payload from events order by seq'):
            d.update(json.dumps([seq,t,k,raw],ensure_ascii=False).encode())
            e=json.loads(raw);ctr['events']+=1
            if k in ['payday','living_costs','bank_monthly','child_costs','study_monthly','creator_income','digital_window']:topics[k]+=1
            if k=='creator_income':ctr['sponsor_minor']+=e['amount_minor']
            if k=='world_created':
                home=e.get('home_city') or 'kyiv'
            elif k=='born':
                places[e['id']]=e.get('city') or home
                real[e['id']]=e.get('real',False)
            elif k=='status_lost':
                places[e['id']]=e['city']
            elif k=='god':
                for who in e['targets']:
                    for op in e['ops']:
                        if op['op']=='move_city':
                            places[who]=op['city']
            elif k=='digital_window':
                windows.append(dict(seq=seq,minute=t,window=e['window']))
            elif k=='effects':
                # Natural worlds must not bypass the recorded publisher.
                assert not any(eff['type']=='post' for _,eff in e['effects']),f'raw post effect at {seq}'
                move_effects(e['effects'])
            if k!='action_resolved':
                continue
            actor=e['id']
            for action in e['actions']:
                if action.get('ok'):ctr['successful_minutes']+=action['minutes']
                posts=[(who,eff) for who,eff in action['effects'] if eff['type']=='post']
                if 'правилам развилки' in action.get('note',''):
                    ctr['denied_policy']+=1
                    assert not action['ok'] and not posts, f'denial with successful post at {seq}'
                    kind='post_denied' if action['primitive']['kind']=='post' or action['note'].startswith('Публикация недоступна') else 'other_denied'
                    digital_activity.append(fact(seq,t,actor,kind,'public'))
                for who,eff in posts:
                    channel=action.get('digital_service') or 'public'  # ordinary stock publication
                    assert channel in ('public','independent'), f'unknown channel at {seq}'
                    assert action['ok'] and who==actor, f'invalid publisher at {seq}'
                    ctr['posts']+=1;ctr['channel_'+str(action.get('digital_service','stock'))]+=1
                    digital_activity.append(fact(seq,t,actor,'post',channel,eff['id']))
                for who,eff in action['effects']:
                    if eff['type']=='cash' and posts:
                        ctr['post_cost_minor']-=eff['amount']
            move_effects([eff for action in e['actions'] for eff in action['effects']])
    return {'minute':now,'counts':dict(ctr),'obligations_and_controls':dict(topics),
            'journal_sha256':d.hexdigest(),'digital_activity':digital_activity,'windows':windows}

def check_city_scope(frames, city, start, end):
    """Expect a closed public channel only in the requested city in [start,end).

    Deliberately evaluate behavioural evidence *before* checking the rule metadata.
    Substituting the ordinary control or all-city closure must fail this same oracle.
    """
    def need(ok, message):
        if not ok:
            raise AssertionError('city behaviour: '+message)
    def target(e): return not e['real'] and e['city']==city
    def inside(e): return start <= e['minute'] < end
    def post(e): return e['kind']=='post' and e['channel']=='public'
    def denied(e): return e['kind'] in ('post_denied','other_denied') and e['channel']=='public'
    for frame in frames:
        rows=frame['digital_activity']
        need(all(e['channel']=='public' for e in rows),'unexpected independent channel in public-only fixture')
        leak=next((e for e in rows if target(e) and inside(e) and post(e)),None)
        need(leak is None,f'public post in {city} during closure: {leak}')
        outside=next((e for e in rows if denied(e) and not(target(e) and inside(e))),None)
        need(outside is None,f'policy denial beyond city/time scope: {outside}')
    rows=frames[-1]['digital_activity']
    allowed=[e for e in rows if not target(e) and inside(e) and post(e)]
    rejected=[e for e in rows if target(e) and inside(e) and denied(e)]
    reopened=[e for e in rows if target(e) and e['minute']>=end and post(e)]
    need(bool(allowed),'no witnessed public publication outside the closed city during the window')
    need(bool(rejected),'no witnessed targeted policy refusal during the window')
    need(bool(reopened),'no witnessed public publication in the reopened city')
    for frame in frames:
        windows=frame['windows']
        assert len(windows)==1, 'wrong number of digital windows'
        w=windows[0]['window']; p=w['rule']
        assert windows[0]['minute']==w['start']==start and w['start']+p['days']*1440==end
        assert p['city']==city and p['service']=='public' and p['open'] is False
    return dict(city=city,start=start,end=end,public_inside_target=0,
                public_inside_other=len(allowed),denied_inside_target=len(rejected),
                post_denied_inside_target=sum(e['kind']=='post_denied' for e in rejected),
                public_target_at_or_after_end=len(reopened),
                witnesses=dict(other_public=allowed[0],target_denied=rejected[0],reopened_public=reopened[0]))

rule=dict(service='public',open=False,city=None,days=30,fee_minor=0,ads=False,retention_days=21,recommendation_pct=100)
with tempfile.TemporaryDirectory(prefix='aiworld-177-check-') as d:
    root=P(d); source=root/'source.db'; q=root/'rule.json'; q.write_text(json.dumps(rule))
    cmd('new','--db',source,'--seed',a.seed,'--residents',a.residents,'--pack',pack); before=digest(source)
    def base():return ('digital-fork','--db',source,'--rule',q)
    def preview():return json.loads(cmd(*base()))
    initial=preview(); city='kyiv'
    assert city in initial['cities'] and len(initial['cities'])>=2, 'need Kyiv and another actual city'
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
    # Same exact oracle must reject both real counterfactual substitutions.
    city_scope=check_city_scope(results['city'],city,0,rule['days']*1440)
    oracle_negative_controls={}
    for substitute in ('control','major'):
        try:
            check_city_scope(results[substitute],city,0,rule['days']*1440)
        except AssertionError as exc:
            assert str(exc).startswith('city behaviour:'), f'{substitute} failed merely on metadata'
            oracle_negative_controls[substitute]=dict(rejected=True,diagnostic=str(exc),
                journal_sha256=results[substitute][-1]['journal_sha256'])
        else:
            raise AssertionError(f'broken city oracle accepted substituted {substitute} journal')
    assert before==digest(source)
    result=dict(seed=a.seed,residents=a.residents,source_sha256=before,source_unchanged=True,cli_sha256=digest(binary),city=city,worlds=results,failures=failures,city_scope=city_scope,city_oracle_negative_controls=oracle_negative_controls)
    out=json.dumps(result,ensure_ascii=False,indent=2); print(out) if not a.output else P(a.output).write_text(out+'\n')
