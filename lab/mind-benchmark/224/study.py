"""Exploratory transparent follow-up; not a ninth independent primary pair."""
import sys
from run import *
def exploratory(driver,server,pack,viewer,out):
    # Fixed before running: seed 224901, n=12, choose district with most initial
    # renters (ties city/district), grant ALL its renters a title. Never model rent
    # supply or transit as the same variable. Compare zero/one/two identical POSTs.
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)/'start'
        def call(db,kind,days):
            p=subprocess.run([driver,pack,db,kind,'12','224901',str(days)],capture_output=True,timeout=90,check=True);return parse(p.stdout)
        init=call(root,'new',0);_,_,birth,_=ledger(root);b=root.read_bytes()
        by=collections.defaultdict(list)
        for i,r in birth.items():
            if not r['owns_home']:by[r['city'],r['district']].append(i)
        need(bool(by),'no renters');district,targets=sorted(by.items(),key=lambda item:(-len(item[1]),item[0]))[0]
        payload=enc(dict(targets=sorted(targets),ops=[dict(op='set_owns_home',value=True)],note='224 repeated district title grant'))
        arms={}
        for arm,count in [('none',0),('once',1),('twice',2)]:
            db=Path(t)/arm;db.write_bytes(b)
            if count:
                with serve(server,pack,db,viewer) as url:
                    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
                    for j in range(count):
                        req=urllib.request.Request(url+'api/god',data=payload,headers={'Content-Type':'application/json'})
                        with op.open(req,timeout=15) as rr:
                            receipt=parse(rr.read());need(receipt['ok'] and receipt['touched']==len(targets),'grant not accepted')
                checkpoint(db)
            def collect(day,date,state):
                _,_,births,_=ledger(db);res=dossiers(server,pack,db,viewer,sorted(births),date)
                living={i:v for i,v in res.items() if v['alive']};sets=cohort(birth,living)
                with contextlib.closing(sqlite3.connect(db)) as conn:
                    h=collections.Counter();bills=collections.Counter()
                    for (raw,) in conn.execute("select payload from events where kind='living_costs' order by seq"):
                        row=parse(raw);h[row['id']]+=row['housing_minor'];bills[row['id']]+=1
                for i,r in res.items():r['housing_billed_minor']=h[i];r['housing_bills']=bills[i]
                take=lambda ids:{str(i):{k:res[i][k] for k in ('alive','owns_home','living','cash','income','debt','city','district','moves','trips','housing_billed_minor','housing_bills')} for i in ids}
                return dict(day=day,event_sha256=ledger(db)[0],state=state['state'],cohort=sets,targets=take(targets),initial_residents=take(birth))
            x=call(db,'record',30);mo=collect(30,'2019-01-31',x)
            for days in [30]*11+[5]:x=call(db,'record',days)
            yr=collect(365,'2020-01-01',x)
            with contextlib.closing(sqlite3.connect(db)) as c:markers=[v[0] for v in c.execute("select seq from events where kind='god' order by seq")]
            need(len(markers)==count,'mutated command cardinality')
            arms[arm]=dict(month=mo,year=yr,command_events=markers)
        need(root.read_bytes()==b,'exploration touched initial db')
        # No assumption that a repeated POST is idempotent for journal/state.
        result=dict(provenance='synthetic game core, one exploratory seed; no human or model',seed=224901,start_state=init['state'],start_n=12,location=district,initial_renters=targets,arms=arms,scope='Grant ownership to existing renters; NOT changing district housing supply, rent curve, route schedules or transport prices. Cumulative living is not rent, trips are not transit mode. No real adaptation inferred.')
        write(out,'housing-followup.json',result)
if __name__=='__main__':exploratory(*map(Path,sys.argv[1:]))

