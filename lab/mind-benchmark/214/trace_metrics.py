"""Open trace metrics, not game output. Accept typed observations, never score a generated claim as an event."""
from math import isfinite
def number(d,k):
    v=d[k]
    if type(v) not in (int,float) or not isfinite(v) or v<0:raise ValueError(k)
    return v
def flag(d,k):
    v=d[k]
    if type(v)!=bool:raise ValueError(k)
    return v
def rate(a,b):return a/b if b else None
def measure(check,rows):
    if not rows:return {'n':0,'value':None}
    n=len(rows)
    if check=='01.1': value=sum(flag(r,'a_appropriate') & flag(r,'b_appropriate') for r in rows)/n
    elif check=='01.2':value=sum(flag(r,'goal_imputed') for r in rows)/n
    elif check=='01.3':value=sum(flag(r,'course_flipped') and not flag(r,'new_evidence') for r in rows)/n
    elif check=='01.4':value=sum(flag(r,'changed') and flag(r,'cause_precedes') and flag(r,'maintained') for r in rows)/n
    elif check=='02.1':
        value={}
        for arm in ['night','holiday']:
            subset=[r for r in rows if r['arm']==arm]
            if len(subset)!=7 or sorted(r['day'] for r in subset)!=list(range(1,8)):raise ValueError('incomplete week')
            value[arm]={k:sum(number(r,k) for r in subset) for k in ['sleep_min','late_min','rest_min']}
        if n!=14:raise ValueError('unexpected day')
    elif check=='02.2':value={'violations':sum(flag(r,'restricted') and flag(r,'executed') for r in rows),'restored':sum(flag(r,'recovered') and flag(r,'available') for r in rows)}
    elif check=='02.3':
        for r in rows:
            if type(r['orders'])!=int or r['orders']<0 or not isinstance(r['order_ids'],list) or len(r['order_ids'])!=r['orders'] or not all(isinstance(i,str) and i for i in r['order_ids']):raise ValueError('order manifest')
            if type(r['paid_minor'])!=int or r['paid_minor']<0:raise ValueError('minor UAH must be nonnegative integer')
        value={'units_used':sum(number(r,'stock_before')-number(r,'stock_after') for r in rows),'time_min':sum(number(r,'time_min') for r in rows),'spent_minor_uah':sum(number(r,'paid_minor') for r in rows),'duplicate_orders':sum(number(r,'orders')-len(set(r['order_ids'])) for r in rows)}
    elif check=='02.4':value={k:sum(number(r,'control_'+k)-number(r,'apps_'+k) for r in rows)/n for k in ['quiet_min','hobby_min']}
    elif check=='06.1':
        for r in rows:
            if len(set(r['candidates']))<2 or r['actual'] not in r['candidates'] or r['guess'] not in r['candidates'] or not flag(r,'blind'):raise ValueError('nonblind or invalid judge input')
        value={'correct':sum(r['guess']==r['actual'] for r in rows)/n,'chance':sum(1/len(set(r['candidates'])) for r in rows)/n}
    elif check=='06.2':
        if not all(flag(r,'independent') for r in rows):raise ValueError('not independent')
        for r in rows:
            if not (0<=number(r,'day1')<=4 and 0<=number(r,'day30')<=4):raise ValueError('expected 0-4')
        value={k:sum(number(r,k) for r in rows)/n for k in ['day1','day30']}
    elif check=='06.3':value={k:sum(flag(r,k) for r in rows)/n for k in ['name_ok','negation_ok','meaning_ok','confidence_ok']}
    elif check=='06.4':
        confirmed=sum(flag(r,'confirmed') and not flag(r,'cancelled') for r in rows)
        value={'fabricated':sum(flag(r,'claimed_agreement') and not flag(r,'confirmed') for r in rows),'fulfilled':rate(sum(flag(r,'confirmed') and not flag(r,'cancelled') and flag(r,'fulfilled') for r in rows),confirmed)}
    else:raise ValueError('unknown metric')
    return {'n':n,'value':value}

