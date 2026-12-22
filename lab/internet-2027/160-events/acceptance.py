"""Native owner flow: real save, subprocess per operation, no fixtures inserted into the game."""
import hashlib, resource, argparse, concurrent.futures, json, os, shutil, sqlite3, subprocess as sp, tempfile, time, collections, pathlib
p=argparse.ArgumentParser();p.add_argument('--game',required=True);p.add_argument('--stock',required=True);p.add_argument('--pack',default='data/world/kyiv-2019');p.add_argument('--seed',type=int,default=160001);p.add_argument('--residents',type=int,default=240);opts=p.parse_args()
game,stock,pack=map(os.path.abspath,(opts.game,opts.stock,opts.pack))
def run(exe,*args,ok=True):
    res=sp.run([exe,*map(str,args)],capture_output=True,text=True)
    if ok and res.returncode:raise AssertionError(res.stderr)
    return res
def digest(path):
    with open(path,'rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
bin_sha={'stock':digest(stock),'candidate':digest(game)}
assert bin_sha['stock']!=bin_sha['candidate'] and 'concert160' not in run(stock,'--help').stdout and 'concert160' in run(game,'--help').stdout,'candidate/stock executable mixup'
durations={}
from contextlib import closing
def clone_world(source,target):
    with closing(sqlite3.connect('file:'+str(source)+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
def dbread(db,sql,p=()):
    with closing(sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)) as c:return c.execute(sql,p).fetchall()
def view(db,a):return send(db,{'type':'view','actor':a})
def send(db,body,expect=True):
    res=run(game,'concert160','--db',db,'--json',json.dumps(body,separators=(',',':')),ok=False)
    if expect:assert not res.returncode,(body,res.stderr);return json.loads(res.stdout)
    assert res.returncode,(body,res.stdout)
    return res.stderr
counter=0
def request(db,a,op,**fields):
    global counter
    v=view(db,a);counter+=1;return dict(type='act',actor=a,world_id=v['world_id'],expected_revision=v['revision'],expected_now=v['now'],request_id=f'i{counter}',op=dict(kind=op,**fields))
def act(db,a,op,**fields):return send(db,request(db,a,op,**fields))
def denied(db,a,reason,op,**fields):
    v=view(db,a);assert reason in send(db,request(db,a,op,**fields),False);assert v==view(db,a)
def advance(exe,db):
    began=time.monotonic();res=run(exe,'run','--db',db,'--pack',pack,'--mind','mock','--parallel','0','--days','1');durations[pathlib.Path(db).stem]=round((time.monotonic()-began)*1000,3);return res
def rows(db):
    return dbread(db,'select t,kind,subject,payload from events order by seq')
def balance(db,who):return view(db,who)['cash_minor']
with tempfile.TemporaryDirectory() as tmp:
    d=pathlib.Path(tmp);base=d/'stock.db'; main=d/'main.db'; control=d/'off.db'; reference=d/'ref.db';fork=d/'fork.db'; broken=d/'broken.db'
    before=time.monotonic();run(stock,'new','--db',base,'--pack',pack,'--seed',opts.seed,'--residents',opts.residents)
    for path in (main,control,reference):clone_world(base,path)
    births=[json.loads(v) for v, in dbread(base,"select payload from events where kind='born'")]
    groups=collections.defaultdict(list)
    for b in births:groups[(b.get('city') or 'kyiv',b['district'])].append(b)
    district,g=max(groups.items(),key=lambda x:len(x[1]))
    assert len(g)>=6,(district,len(g));h,s,b,c,no,ex=[x['id'] for x in g[:6]]
    v=view(main,h);assert not v['enabled'] and not v['concerts'] and len(rows(main))==len(rows(base))
    denied(main,h,'выключена','publish',service='Eventbrite',title='До',venue='Сцена',artist=s,start=120,minutes=45,capacity=2,price_minor=1001,work=None)
    act(main,h,'enable')
    def publish(db,title,start,cap=2):return act(db,h,'publish',service='Eventbrite',title=title,venue='Клуб в районе',artist=s,start=start,minutes=45,capacity=cap,price_minor=1001,work=None)
    publish(main,'Первая программа',120,3)
    denied(main,h,'подтвержд','confirm_set',concert=1)
    denied(main,b,'подтвердил','buy',concert=1)
    act(main,s,'confirm_set',concert=1);act(main,h,'invite',concert=1,friend=b);assert view(main,no)['concerts'][0]['invited_by'] is None
    orig=balance(main,b);req=request(main,b,'buy',concert=1)
    clone_world(main,fork);assert 'Другой мир' in send(fork,req,False)
    # Inject a storage failure only in a disposable copy. The charge is inserted
    # before the metadata write; rollback must restore both balance and seat.
    fault=d/'fault.db';clone_world(main,fault)
    fq=request(fault,b,'buy',concert=1);before_fault=view(fault,b)
    with sqlite3.connect(fault) as cx:cx.execute("create trigger stop_update before update on meta when NEW.key='internet_160_v1' begin select raise(abort,'synthetic interrupted write'); end")
    assert 'synthetic interrupted write' in send(fault,fq,False) and view(fault,b)==before_fault
    with sqlite3.connect(fault) as cx:cx.execute("drop trigger stop_update")
    assert send(fault,fq)['accepted'] and send(fault,fq)['repeated'] and balance(fault,b)==orig-1001
    res=send(main,req);assert res['accepted'] and not res['repeated'] and balance(main,b)==orig-1001
    assert send(main,req)['event_ref']==res['event_ref'] and balance(main,b)==orig-1001
    wrong=dict(req,op={'kind':'plan','concert':1});assert 'Повтор номера' in send(main,wrong,False)
    act(main,b,'plan',concert=1);act(main,c,'buy',concert=1);act(main,no,'buy',concert=1)
    denied(main,ex,'Все места','buy',concert=1)
    act(main,h,'postpone',concert=1,start=240);post=view(main,b)['concerts'][0];assert not post['confirmed'] and post['own']['seat']=='registered' and post['start']==240
    act(main,no,'return',concert=1);assert view(main,no)['concerts'][0]['own']['refund']==1001
    act(main,s,'confirm_set',concert=1);act(main,b,'plan',concert=1)
    # Two independent connections compete for exactly one vacancy, both with same previous revision.
    a1,a2=ex,g[6]['id'] if len(g)>6 else next(i['id'] for i in births if i['id'] not in {h,s,b,c,no,ex})
    contenders=[request(main,i,'buy',concert=1) for i in (a1,a2)]
    def compete(q):return run(game,'concert160','--db',main,'--json',json.dumps(q),ok=False)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:out=list(pool.map(compete,contenders))
    assert sorted(q.returncode==0 for q in out)==[False,True];winner=[a1,a2][next(i for i,q in enumerate(out) if q.returncode==0)]
    assert view(main,h)['concerts'][0]['sold']==3;act(main,winner,'return',concert=1)
    assert view(main,winner)['concerts'][0]['own']['refund']==800
    denied(main,winner,'уже выполнен','return',concert=1)
    # Registered but no plan: no attendance. Consumer cannot disable with pending money.
    denied(main,h,'Сначала','disable')
    held=view(main,h)['concerts'][0]['reserve_minor'];assert held==2203,held
    checksum=lambda f:dbread(f,'SELECT seq,t,payload FROM events ORDER BY seq')
    advance(stock,reference);advance(game,control);assert checksum(control)==checksum(reference)
    advance(game,main)
    final=view(main,h)['concerts'][0];assert final['phase']=='finished' and final['attended']==1 and final['reserve_minor']==0,final
    assert view(main,b)['concerts'][0]['own']['seat']=='attended';assert view(main,c)['concerts'][0]['own']['seat']=='absent'
    assert final['income_minor']==1102 and view(main,s)['concerts'][0]['income_minor']==1101
    actions=[json.loads(x) for x, in dbread(main,"select payload from events where kind='action_resolved' and json_extract(payload,'$.intent')='Концерт'")]
    assert sorted((q['id'],q['actions'][0]['minutes']) for q in actions)==sorted((i,45) for i in (b,s,h))
    cashsum=0
    for body, in dbread(main,"select payload from events where kind='effects' and json_extract(payload,'$.cause') in ('Расчёт концерта','Операция афиши','Концерт отменён')"):
        for i,e in json.loads(body)['effects']:
            if e['type']=='cash':cashsum+=e['amount']
    assert cashsum==0,cashsum
    # Same resident has an actual shift. Two free-time locals stage the concert, if available.
    # Guaranteed refusal in the creator path uses an employed founder; no invented shifts.
    free=lambda x:x['profession'] in (None,'unemployed','pensioner','freelancer')
    employed=next(x for x in births if not free(x));wh=employed['id'];wa=next(x['id'] for x in births if x['id']!=wh)
    denied(main,wh,'сменой','publish',service='Ticketmaster',title='Рабочий полдень',venue='Зал',artist=wa,start=1440+620,minutes=50,capacity=1,price_minor=900,work=None)
    # In a fresh copy, the same performer and host may be free while a real buyer works.
    shifted=d/'shift.db';clone_world(base,shifted)
    trio=next((xs for xs in groups.values() if sum(free(x) for x in xs)>=2 and any(not free(x) for x in xs)),None)
    assert trio is not None,'no natural co-located mix on holdout seed'
    sh,sa=[x['id'] for x in trio if free(x)][:2];sg=next(x['id'] for x in trio if not free(x))
    act(shifted,sh,'enable');act(shifted,sh,'publish',service='Ticketmaster',title='Дневная программа',venue='Местный клуб',artist=sa,start=620,minutes=45,capacity=2,price_minor=901,work=None)
    act(shifted,sa,'confirm_set',concert=1);act(shifted,sg,'buy',concert=1);denied(shifted,sg,'сменой','plan',concert=1)
    assert view(shifted,sg)['concerts'][0]['own']['seat']=='registered'
    # Separate cancellation exercises release of a real escrow and re-read via stock engine.
    publish(main,'Отменённый концерт',1440+240);act(main,s,'confirm_set',concert=2)
    bc=balance(main,c);act(main,c,'buy',concert=2);act(main,h,'cancel',concert=2);assert balance(main,c)==bc
    act(main,h,'disable');assert not view(main,b)['enabled'];assert not run(stock,'report','--db',main,'--pack',pack,ok=False).returncode
    ledger=d/'ledger.db';clone_world(main,ledger)
    with sqlite3.connect(ledger) as cx:
        seq=cx.execute("select seq from events where kind='effects' and json_extract(payload,'$.cause')='Расчёт концерта' limit 1").fetchone()[0]
        cx.execute("update events set payload=json_set(payload,'$.effects[0][1].amount',0) where seq=?",(seq,))
    assert 'проводки' in send(ledger,dict(type='view',actor=b),False)
    clone_world(main,broken)
    with sqlite3.connect(broken) as cx:cx.execute("delete from meta where key='internet_160_v1'")
    assert 'Утеряно' in send(broken,dict(type='view',actor=b),False)
    print(json.dumps({'seed':opts.seed,'residents':opts.residents,'district':district,'group':len(g),'host':h,'artist':s,'spectator':b,'control_events':len(rows(control)),'ticket_price':1001,'partial_refund':800,'postponed_refund':1001,'organizer_income':1102,'artist_income':1101,'spectator_delta':-1001,'sum_delta_after_settlement':cashsum,'sold_out_denials':1,'concurrent_winners':1,'elapsed_minutes_each':[45,45,45],'registered_did_not_attend':c,'after_restart':'pass','day_wall_ms':durations,'bin_sha256':bin_sha,'max_child_rss_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'world_bytes':main.stat().st_size,'stock_world_bytes':reference.stat().st_size,'elapsed_s':round(time.monotonic()-before,3)},ensure_ascii=False))
