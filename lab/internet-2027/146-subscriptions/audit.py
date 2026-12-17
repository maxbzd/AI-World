"""Independent, read-only price/calendar oracle. Never uses the gameplay projection.
Strict about the receipt types it understands; unknown types do not pass the audit."""
import argparse, calendar, datetime as dt, json, sqlite3
from pathlib import Path
EPOCH=dt.datetime(2019,1,1)
def next_period(minute,anchor):
    t=EPOCH+dt.timedelta(minutes=minute)
    y,m=(t.year+1,1) if t.month==12 else (t.year,t.month+1)
    out=t.replace(year=y,month=m,day=min(anchor,calendar.monthrange(y,m)[1]))
    return (out-EPOCH)//dt.timedelta(minutes=1)
def audit(db):
    db=Path(db).resolve()
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:
        c.execute('BEGIN')
        rows=c.execute('select seq,t,kind,subject,payload from events order by seq')
        offers={};subs={};ids=set();periods=set();movements={};trials=set();num=0;total=0
        for seq,t,k,subj,p in rows:
            z=json.loads(p)
            assert (k=='subscription_v1')==(z.get('type')=='subscription_v1'),('bad private index',seq)
            if k!='subscription_v1':continue
            assert subj is None
            rec=z['record'];r=rec['request'];a=r['action'];who=r['actor'];kind=a['kind']
            assert rec['seq']==seq and r['expected_revision']==seq-1 and r['expected_minute']==t and r['request_id'] not in ids
            ids.add(r['request_id']);paid=0;end=None;to=None;auth=0
            if kind=='offer':
                offers[seq]=[who,a['single_minor'],a['family_minor'],a['trial_days']]
            elif kind=='start':
                oid=a['offer'];seller,single,family,days=offers[oid];tier=a['tier']
                assert (oid,who) not in trials;trials.add((oid,who));day=(EPOCH+dt.timedelta(minutes=t)).day
                if days:end=t+days*1440;day=(EPOCH+dt.timedelta(minutes=end)).day
                else:end=next_period(t,day);paid={'single':single,'family':family}[tier];to=seller
                subs[seq]=dict(payer=who,offer=oid,due=end,anchor=day,next=None)
            elif kind in ['next','cancel','renew']:
                sid=a['subscription'];s=subs[sid];oid=s['offer']
                assert who==s['payer'] and a['due']==s['due'];seller,single,family,_=offers[oid];price={'single':single,'family':family}
                if kind=='next':s['next']=a['tier'];auth=price[s['next']]
                if kind=='cancel':assert s['next'] is not None;s['next']=None
                if kind=='renew':
                    assert t>=s['due'] and (sid,s['due']) not in periods;periods.add((sid,s['due']))
                    paid=price[s['next']];to=seller;s['next']=None
                    if t>s['due']:s['anchor']=(EPOCH+dt.timedelta(minutes=t)).day
                    end=next_period(t,s['anchor']);s['due']=end
            else:assert kind in ['invite','accept','leave']
            assert (rec['amount_minor'],rec['through'],rec['recipient'],r['quote_minor'])==(paid,end,to,auth or paid),(seq,kind)
            if paid:
                assert paid>0 and who!=to
                movements[who]=movements.get(who,0)-paid;movements[to]=movements.get(to,0)+paid;total+=paid;num+=1
        assert sum(movements.values())==0
        return dict(subscription_events=len(ids),paid_count=num,paid_minor=total,movements=movements,renewed_periods=len(periods))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('db');a=ap.parse_args();print(json.dumps(audit(a.db),sort_keys=True))
