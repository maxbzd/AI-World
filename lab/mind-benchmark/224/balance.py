"""224: synthetic world audit, standard library only; no external endpoints."""
import argparse, collections, contextlib, decimal, hashlib, json, math, os, re, shutil, sqlite3, statistics as st, subprocess, tempfile, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
SEEDS=tuple(range(223001,223009))
def need(p,msg):
    if not p: raise ValueError(msg)
def keyed(pairs):
    d=dict(pairs);need(len(d)==len(pairs),"duplicate key");return d
def parse(s):
    def bad(x): raise ValueError("nonfinite literal")
    return json.loads(s,object_pairs_hook=keyed,parse_constant=bad)
def enc(d): return json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def load(p):return parse(Path(p).read_bytes())
def lines(p):return [parse(l) for l in Path(p).read_bytes().splitlines()]
def indexed(rows,key):
    out={r[key]:r for r in rows};need(len(out)==len(rows),"duplicate "+key);return out
def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def verify_inputs(inp):
    for n,v in load(ROOT/'pins.json').items():
        for f,h in v['files'].items():need(blob((inp/n/f).read_bytes())==h,"input blob "+n+"/"+f)
def ratio(a,b): return round(a/b,8) if b else None
def quant(v,p):
    if not v:return None
    return sorted(v)[max(0,math.ceil(len(v)*p)-1)]
def stats(a):return dict(n=len(a),mean=ratio(sum(a),len(a)),p50=quant(a,.5),p90=quant(a,.9),max=max(a,default=None))
def top(a):
    need(all(x>=0 for x in a),"negative income cannot enter nonnegative top share")
    return ratio(sum(sorted(a,reverse=True)[:math.ceil(.1*len(a))]),sum(a))
def cohort(start,end):
    s,e=set(start),set(end);return dict(retained=sorted(s&e),exits=sorted(s-e),entrants=sorted(e-s))
def counterexamples():
    a=[3,3,8,8];b=[1,1,13,13];c=[5,15];d=[4,4]
    return dict(provenance="fixture; illustrative units, not residents",mean_masks=dict(before=a,after=b,mean_before=st.mean(a),mean_after=st.mean(b),bottom_two_losses=[b[i]-a[i] for i in (0,1)]),levelling_down=dict(before=c,after=d,range_before=max(c)-min(c),range_after=max(d)-min(d),individual_changes=[y-x for x,y in zip(c,d)]),composition=dict(before={"a":0,"b":10},after={"b":10,"c":30},fixed_survivor_delta=0,cross_section_mean_delta=15,exited="a",entered="c"),empty_share=top([]))
def minor(x):
    v=decimal.Decimal(str(x))*100;need(v.is_finite() and abs(v-v.to_integral_value())<=decimal.Decimal('0.000001'),"fraction of minor unit");return int(v.to_integral_value())
def wallet(f):return minor(f['cash_uah'])-minor(f['deposit_uah'])
def path_ref(x):
    need(all(x.get(k) not in (None,'') for k in ('source','city','year','units')),"incomplete real-world reference");return x
def resolved_city(ev,home):
    need(bool(ev.get("city") or home),"unresolved city");return ev.get("city") or home
def ledger(p):
    need(not any(Path(str(p)+s).exists() for s in ('-wal','-journal')),"open journal")
    with contextlib.closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        h=hashlib.sha256();birth={};events=0;home=None;tall=collections.defaultdict(collections.Counter)
        for seq,t,k,sub,payload in db.execute('select seq,t,kind,subject,payload from events order by seq'):
            events+=1;need(seq==events,"event gap");h.update(enc([seq,t,k,sub,payload])+b'\n');v=parse(payload)
            if k=='world_created':home=v['home_city']
            if k=='born':
                v['city']=resolved_city(v,home)
                i=v['id'];need(i not in birth,"duplicate birth");birth[i]=v
            if k!='action_resolved':continue
            i=v['id'];need(i in birth,"orphan event")
            for a in v['actions']:
                pr=a['primitive'];kind=pr['kind'];act=pr.get('activity');m=a['minutes'];need(isinstance(m,int) and m>=0,"negative time")
                if kind=='buy':tall[i]['buy_attempts']+=1;tall[i]['buys_ok']+=int(a['ok'])
                if not a['ok']:continue
                if kind=='spend_time' and act=='work_extra':tall[i]['work_extra']+=m
                if (kind=='spend_time' and act=='sleep') or (kind=='leisure' and act in ('book','games','series','video','walk','sleep','party','sport')):tall[i]['rest_proxy']+=m
        return h.hexdigest(),events,birth,tall
@contextlib.contextmanager
def serve(server,pack,db,viewer):
    env={k:os.environ[k] for k in ('PATH','LANG') if k in os.environ};env.update(AIWORLD_MIND='mock',AIWORLD_PARALLEL='0',TOKIO_WORKER_THREADS='1')
    pr=subprocess.Popen([server,'--db',db,'--pack',pack,'--port','0','--static',viewer],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    try:
        match=re.search(r'http://127\.0\.0\.1:\d+/',pr.stdout.readline());need(match,"no loopback server");yield match.group(0)
    finally:
        pr.terminate()
        try:pr.wait(timeout=5)
        except subprocess.TimeoutExpired:pr.kill();pr.wait(timeout=5)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):raise ValueError("unexpected redirect")
def checkpoint(db):
    with contextlib.closing(sqlite3.connect(db)) as conn:
        result=conn.execute("pragma wal_checkpoint(truncate)").fetchone();need(result[0]==0,"busy checkpoint")
def dossiers(server,pack,db,viewer,ids,day="2019-01-31"):
    out={};op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with serve(server,pack,db,viewer) as url:
        for i in ids:
            with op.open(url+'api/resident/'+str(i),timeout=15) as r:v=parse(r.read())
            need(v['id']==i and v['today']==day,"wrong resident or horizon");f=v['finance'];s=v['residence'];w=v['work']
            out[i]=dict(alive=v['alive'],city=s['city_id'],district=s['district'],owns_home=s['owns_home'],profession=w['profession'],cash=wallet(f),income=sum(minor(f[k]) for k in ('earned_wages_uah','earned_dividends_uah','earned_creator_uah','earned_business_payout_uah')),debt=sum(x['principal_minor'] for x in f['loans']),living=minor(f['spent_living_uah']),trips=v['mobility']['trips'],moves=v['mobility']['moves'])
            need(out[i]['debt']>=0,"negative principal")
    checkpoint(db)
    return out
def check(actual,expected):
    for k in ('state','sha256','events'):need(actual[k]==expected[k],"reference mismatch "+k)
def run_world(cfg,seed,refs):
    driver,server,pack,viewer=cfg
    def run(db,kind,d):
        r=subprocess.run([driver,pack,db,kind,'100',str(seed),str(d)],env={'AIWORLD_MIND':'mock','AIWORLD_PARALLEL':'0','TOKIO_WORKER_THREADS':'1'},capture_output=True,check=True,timeout=50);return parse(r.stdout)
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)/'start';st0=run(root,'new',0);need(st0['game_seed']==seed,'seed')
        rootbytes=root.read_bytes();h,n,birth,_=ledger(root)
        ref=refs[f's{seed}'];check(dict(state=st0['state'],events=n,sha256=h),dict(state=ref['core']['state'],events=ref['events'],sha256=ref['sha256']))
        need(len(birth)==100 and all(not x['real'] for x in birth.values()),'synthetic starting cohort')
        data={};m={};proof={}
        for arm,action in [('base','record'),('housing','housing')]:
            db=Path(t)/arm;db.write_bytes(rootbytes);state=run(db,action,30);h,n,bs,tm=ledger(db);ref=refs[f's{seed}-{arm}']
            p=dict(state=state['state'],sha256=h,events=n);check(p,dict(state=ref['core']['state'],events=ref['events'],sha256=ref['sha256']))
            d=dossiers(server,pack,db,viewer,sorted(bs))
            need(ledger(db)[:2]==(h,n),'read changed journal')
            need(bs==birth,'composition changed: report attrition before balanced comparison')
            need(all(x['alive'] for x in d.values()),'loss from fixed cohort; do not silently drop')
            need(len(d)==100 and state['focus_cash_minor']==d[1]['cash'] and state['focus_home']==d[1]['owns_home'],"dossier/driver mismatch")
            for i,x in d.items():
                x.update({k:tm[i][k] for k in ('work_extra','rest_proxy','buy_attempts','buys_ok')})
                x['changed_profession']=int(x['profession']!=birth[i]['profession']);x['migrated_district']=int((x['city'],x['district'])!=(birth[i]['city'],birth[i]['district']))
            data[arm]=d;proof[arm]=p
        need(data['base'][1]['owns_home']!=data['housing'][1]['owns_home'],'ineffective treatment')
        need(root.read_bytes()==rootbytes,'initial state changed')
        for arm,d in data.items():
            val=lambda k:[x[k] for x in d.values()]
            m[arm]={k:stats(val(k)) for k in ('cash','income','debt','living','work_extra','rest_proxy','buy_attempts','buys_ok')}
            m[arm].update(top_decile_income_share=top(val('income')),debtors=sum(x>0 for x in val('debt')),migrations=sum(val('migrated_district')),trips=sum(val('trips')),profession_changes=sum(val('changed_profession')),buy_success_per_logged_attempt=ratio(sum(val('buys_ok')),sum(val('buy_attempts'))))
        poor=sorted(birth,key=lambda i:(birth[i]['cash_minor'],i))[:25]
        def diff(ids):
            o={'n':len(ids)}
            for k in ('cash','income','debt','living','work_extra','rest_proxy','buys_ok','changed_profession','migrated_district','trips'):
                a=[data['housing'][i][k]-data['base'][i][k] for i in ids];o[k]=dict(total=sum(a),lower=sum(z<0 for z in a),higher=sum(z>0 for z in a))
            return o
        groups={'all':list(birth),'initial_bottom_cash_quartile':poor,'initial_owners':[i for i,x in birth.items() if x['owns_home']],'initial_nonowners':[i for i,x in birth.items() if not x['owns_home']]}
        focus={k:{j:v[1][j] for j in ('city','district','owns_home','cash','income','living','moves','trips')} for k,v in data.items()}
        return dict(seed=seed,initial_state=st0['state'],starting_cash_bottom_max_minor=birth[poor[-1]]['cash_minor'],focus_in_bottom=1 in poor,arms=m,proof=proof,focus=focus,delta={k:diff(ids) for k,ids in groups.items()},population=dict(start=100,retained=100,exited=0,entered=0))

