#!/usr/bin/env python3
"""Synthetic SQL planner and row-materialisation comparison, not desktop startup."""
import json, sqlite3, statistics, time
BASE = """SELECT seq,t,payload FROM (SELECT seq,t,payload FROM events WHERE
(subject=?1 AND (?2 OR kind <> 'reflected') AND kind NOT IN ('payday','living_costs','consumption'))
OR kind='god' ORDER BY seq DESC LIMIT ?3*4) ORDER BY seq"""
NEW = """SELECT seq,t,payload FROM events WHERE subject=?1 AND (?2 OR kind<>'reflected')
AND kind NOT IN ('god','payday','living_costs','consumption')
UNION ALL SELECT seq,t,payload FROM events WHERE kind='god' ORDER BY seq DESC"""
def window(c, mode, limit=20):
    data=[]
    sql=BASE if mode=='stock' else NEW
    args=(17,1,limit) if mode=='stock' else (17,1)
    for seq,t,s in c.execute(sql,args):
        p=json.loads(s)
        if p['type']=='god' and 17 not in p['targets']:continue
        data.append(seq)
        if mode=='new' and len(data)==limit:break
    return data[-limit:] if mode=='stock' else data[::-1]
def case(label, trailing):
    c=sqlite3.connect(':memory:')
    c.executescript("""CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT);
    CREATE INDEX events_subject ON events(subject,seq); CREATE INDEX events_kind ON events(kind,seq);""")
    c.executemany('INSERT INTO events VALUES(?,?,?,?,?)',((n,n%255,'died',n%400,json.dumps(dict(type='died',id=n%400,cause='load only'))) for n in range(1,80001)))
    c.executemany("INSERT INTO events VALUES(?,3,'god',NULL,?)",((80001+i,json.dumps(dict(type='god',targets=[2],ops=[],note='load only'))) for i in range(trailing)))
    times={k:[] for k in ['stock','new']}
    for i in range(20):
        for k in (['stock','new'] if i%2 else ['new','stock']):
            t=time.perf_counter_ns();result=window(c,k);times[k].append((time.perf_counter_ns()-t)/1000)
    expected=list(range(72017,80000,400))
    assert window(c,'new')==expected
    print(json.dumps(dict(label=label,ordinary=80000,other_god=trailing,stock_count=len(window(c,'stock')),new_count=len(expected),
        sql_python_p50_us={k:round(statistics.median(v),2) for k,v in times.items()},sqlite=sqlite3.sqlite_version,
        plan=[r[3] for r in c.execute('EXPLAIN QUERY PLAN '+NEW,(17,1))]),sort_keys=True))
if __name__=='__main__':
    case('ordinary',0);case('foreign-interventions',1200)
