"""Independently reconcile recorded SQLite event IDs and reopened state; keep business failures red."""
import json, math
from audit import need, Violation
from copy import deepcopy
def pairs(p):
    d={}
    for k,v in p:
        need(k not in d,'input','duplicate key');d[k]=v
    return d
def bad(x):raise ValueError('invalid JSON numeral: '+x)
def parse(text):return json.loads(text,object_pairs_hook=pairs,parse_constant=bad)
def totals(s):return [p['cash'] for p in s['people']]+[sum(f['cash'] for f in s['firms'])]
def diff(a,b):return [x-y for x,y in zip(a,b)]
def loans(s):return sum(l['principal_minor'] for p in s['people'] for l in p['loans'])
LOAN=['consumer loan','partial repayment','full early repayment','nothing owed']
FIRM=['open synthetic firm','set terms','partner invests','no second investment without new offer','set test price','buyer A','buyer B same product','minority cannot close','owner closes','closed firm','no sale after closure']
TRANSFER=['intended transfer','resubmit without operation id','insufficient funds']
ROWS={'firm':FIRM,'same_amount_after_restart':TRANSFER,'loan6':LOAN,'loan24':LOAN,'payday_baseline':['one ordinary calendar month']}
def validate(x):
    branches=x['branches'];need(set(branches)==set(ROWS),'root','missing branch');first=branches['loan6'][0]['before']
    need(x['actions']==sum(map(len,ROWS.values())) and x['original_unchanged'] is True,'root','roster')
    issues=[];res={'core_contract_failures':issues,'mutations_are_not_core_failures':True}
    def issue(id,kind,expected,actual):
        if expected!=actual:issues.append(dict(first_event=id,contract=kind,expected=expected,actual=actual))
    for key,labels in ROWS.items():
        prev=first;rows=branches[key]
        need(len(rows)==len(labels),key,'missing observation')
        for n,(label,r) in enumerate(zip(labels,rows)):
            seq=10+n;id=key+':'+str(seq);b,a=r['before'],r['after']
            need(label==r['label'],id,'order');need(b==prev,id,'continuity');prev=a
            for s in (b,a):
                need([p['id'] for p in s['people']]==[1,2,3,4],id,'resident roster')
                need(all(type(v) is int for v in totals(s)),id,'cash type')
            if key=='payday_baseline':
                w=r['paydays'];need(r['first']==10 and r['event_count']==r['last']-r['first']+1 and a['clock']-b['clock']==32*1440,id,'calendar')
                need([p['id'] for p in w]==[1,2,3,4] and len({p['seq'] for p in w})==4,id,'payday roster')
                for v,person0,person1 in zip(w,b['people'],a['people']):
                    need(type(v['amount']) is int and v['amount']>0 and v['time']<=a['clock'] and person1['earned_wages']-person0['earned_wages']==v['amount'],key+':'+str(v['seq']),'wage receipt')
                res['payroll']={'count':len(w),'amount_per_person':w[0]['amount'],'events':r['event_count'],'days':32};continue
            need(r['seq']==seq and b['clock']==r['time']==a['clock'],id,'event clock')
            o=r['command'];v=r['resolved'];need(v['primitive']['kind']==o['op']['kind'],id,'primitive')
            ok=label not in ('insufficient funds','nothing owed','no second investment without new offer','minority cannot close','closed firm','no sale after closure')
            need(v['ok'] is ok and (v['minutes']>0 if ok else v['minutes']==0),id,'outcome/time')
            actual=diff(totals(a),totals(b))
            expect=[0]*5
            if key=='same_amount_after_restart':
                if n<2:expect=[12345,-12345,0,0,0]
                if n==1:issue(id,'one intended transfer when resubmitted without an operation ID',12345,a['people'][0]['cash']-first['people'][0]['cash'])
            elif key.startswith('loan'):
                net=(120000,-10000,-110000,0)[n];expect[2]=net
                need(loans(a)-loans(b)==net,id,'principal')
                if n==0:
                    months=int(key[4:]);loan=a['people'][2]['loans'][0];rate=.35/12
                    due=math.ceil(120000*rate/(1-(1+rate)**(-months)))
                    need(abs(loan['apr']-.35)<1e-7 and loan['months_left']==months and loan['payment_minor']==due,id,'annuity')
                    res[key]={'months':months,'apr':.35,'monthly_payment':due,'principal_minor':120000}
            elif key=='firm':
                if n==0:expect=[-2000000,0,0,0,2000000]
                if n==2:expect=[0,-200000,0,0,200000]
                if n in (5,6):
                    person=2 if n==5 else 3;expect[person]=-12345;expect[4]=12345
                    sale=[v for _,v in v['effects'] if v['type']=='sale']
                    need(len(sale)==1 and sale[0]['business']==1 and sale[0]['amount_minor']==12345,id,'sale journal')
                    if n==5:issue(id,'seller receipt under 345 platform fee',12000,actual[4])
                if 2<=n<8:need(a['firms'][0]['stakes']=={'2':.25},id,'equity without cash conversion')
                if n==8:
                    need(not a['firms'][0]['open'] and a['firms'][0]['cash']==0,id,'closure')
                    pool=b['firms'][0]['cash']
                    # A legal rounding allocator may give the tie to either owner, but not both.
                    need(actual[0] in (pool*3//4,(pool*3+3)//4) and actual[1] in (pool//4,(pool+3)//4) and actual[2:]==[0,0,-pool],id,'closure recipients')
                    issue(id,'no currency creation at liquidation',pool,actual[0]+actual[1]);expect=actual
                need(a['firms'][0]['sales']-sum(f['sales'] for f in b['firms'])==(12345 if n in (5,6) else 0),id,'sales revenue')
            need(actual==expect,id,'wallet deltas')
            if not ok:need(not v['effects'] and a==b,id,'rejected write')
            if key in ('loan6','loan24','same_amount_after_restart') or (key=='firm' and n!=8):
                posted=[0]*4
                for person,d in v['effects']:
                    if d['type']=='cash':posted[person-1]+=d['amount']
                need(posted==actual[:4],id,'journal wallets')
    return res
def mutants(x):
    for tag,fn,branch,index in [
        ('missing event',lambda row:row.update(seq=92),'firm',4),
        ('lost balance',lambda row:row['after']['people'][2].update(cash=0),'firm',5),
        ('wrong seller',lambda row:next(d for _,d in row['resolved']['effects'] if d['type']=='sale').update(business=2),'firm',5),
        ('twice principal',lambda row:row['after']['people'][2]['loans'][0].update(principal_minor=240000),'loan6',0),
        ('wrong prior',lambda row:row['before']['people'][2].update(cash=0),'loan24',1),
        ('false success',lambda row:row['resolved'].update(ok=True),'loan6',3),
        ('wrong wage',lambda row:row['paydays'][0].update(amount=1),'payday_baseline',0)]:
        c=deepcopy(x);fn(c['branches'][branch][index])
        try:validate(c)
        except Violation as e:
            need(e.event==branch+':'+str(24 if tag=='wrong wage' else 10+index),'mutation',tag);yield {'test':tag,'first_event':e.event,'cause':e.code};continue
        raise AssertionError('accepted '+tag)
