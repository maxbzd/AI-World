"""Regression: a different venue label cannot double-book a district, and the
native day's actual previous action is not erased when a stage is about to open.
No hand-inserted schedule: discover the conflict on an untouched sibling save."""
import argparse, collections, contextlib, json, pathlib, shutil, sqlite3, subprocess, tempfile
p=argparse.ArgumentParser();p.add_argument('--game',required=True,type=pathlib.Path);p.add_argument('--seed',default=160753,type=int);o=p.parse_args();game=o.game.resolve()
def run(*args,ok=True):
    r=subprocess.run([game,*map(str,args)],text=True,capture_output=True)
    if ok:assert not r.returncode,r.stderr
    return r
def act(a,kind,expect=True,**extra):
    v=view(a);body=dict(type='act',actor=a,world_id=v['world_id'],expected_revision=v['revision'],expected_now=v['now'],request_id='c'+str(v['revision'])+'-'+kind,op=dict(kind=kind,**extra))
    return run('concert160','--db',db,'--json',json.dumps(body),ok=expect)
def view(a):return json.loads(run('concert160','--db',db,'--json',json.dumps(dict(type='view',actor=a))).stdout)
def rows(path,sql,args=()):
    with contextlib.closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True)) as c:return c.execute(sql,args).fetchall()
def day(path):run('run','--db',path,'--mind','mock','--parallel','0','--days','1')
def timelines(path):
    return [(t,a,body['intent'],sum(x['minutes'] for x in body['actions'] if x['ok'])) for t,a,raw in rows(path,"select t,subject,payload from events where kind='action_resolved' order by seq") for body in [json.loads(raw)]]
with tempfile.TemporaryDirectory() as d:
    d=pathlib.Path(d);db=d/'concert.db';ref=d/'base.db';run('new','--db',db,'--seed',o.seed,'--residents',240)
    with contextlib.closing(sqlite3.connect(db)) as src,contextlib.closing(sqlite3.connect(ref)) as dst:src.backup(dst)
    day(ref);people=view(0)['people'];by_id={r['id']:r for r in people};district=collections.defaultdict(list)
    for r in people:district[r['city'],r['district']].append(r['id'])
    chosen=None
    for t,h,intent,minutes in timelines(ref):
        peers=[a for a in district[by_id[h]['city'],by_id[h]['district']] if a!=h]
        if len(peers)>=3 and (t+18<530 or 1085<t<1400) and minutes>=3:chosen=(t,h,intent,minutes,peers);break
    assert chosen,'seed provides no suitable native scheduled activity';t,h,intent,minutes,peers=chosen
    s,b,other=peers[:3];act(h,'enable')
    common=dict(service='Eventbrite',title='Нативный конфликт',venue='Большой зал',artist=s,start=t+1,minutes=10,capacity=2,price_minor=223,work=None)
    act(h,'publish',**common)
    alias=act(other,'publish',expect=False,**dict(common,venue='Другое имя зала',artist=h))
    assert alias.returncode and 'площадка заняты' in alias.stderr and len(view(0)['concerts'])==1,alias.stderr
    act(s,'confirm_set',concert=1);act(b,'buy',concert=1);act(b,'plan',concert=1)
    cash=view(b)['cash_minor'];day(db);v=view(b);event=v['concerts'][0]
    assert (t,h,intent,minutes) in timelines(db),'real activity changed unexpectedly'
    assert event['phase']=='cancelled' and event['attended']==0 and event['own']['refund']==223 and event['own']['seat']=='returned',event
    print(json.dumps(dict(seed=o.seed,host=h,native_action=intent,native_action_start=t,native_action_minutes=minutes,concert_start=t+1,alias_denied=True,final_phase=event['phase'],attended=event['attended'],refund=event['own']['refund']),ensure_ascii=False))
