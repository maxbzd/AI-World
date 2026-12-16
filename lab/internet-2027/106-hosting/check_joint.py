"""Verify adjacency, charges and exact replay of completed joint trials."""
from pathlib import Path
import argparse
import hashlib
import json
import sqlite3

def journal(path):
    assert not Path(str(path)+'-wal').exists(), 'close the synthetic copy first'
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True) as db:
        return db.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('original',type=Path)
    p.add_argument('repeated',type=Path)
    p.add_argument('seeds',type=int,nargs='+')
    a=p.parse_args()
    if not __debug__ or len(a.seeds)!=len(set(a.seeds)):
        raise SystemExit('enable assertions, distinct seeds required')
    for seed in a.seeds:
        rows=journal(a.original/f'{seed}.db')
        assert json.loads(rows[0][-1])['seed']==seed
        seq=[(n,t,kind,json.loads(p)['record']) for n,t,kind,_,p in rows
             if kind in ('registry','attention','hosting')]
        charges=0
        slots=0
        receipts=[]
        for i,(n,t,kind,r) in enumerate(seq):
            if kind!='hosting':
                continue
            x=r['request']
            charge=r['effect']['amount_minor']
            charges+=charge
            receipts.append(n)
            if x['actor'] is None:
                assert x['action']['kind']=='demand' and r['effect']['served']==7
            else:
                m,u,k,y=seq[i+1]
                intent=y['intent']
                assert (m,u,k,intent['actor'],intent['expected_revision'])==(n+1,t,'attention',x['actor'],n)
                assert intent['command']['duration_minutes']==1
                slots+=1
        assert len(receipts)==5 and charges==2400 and slots==4
        if seed>=106201:
            assert rows==journal(a.repeated/f'{seed}.db')
        key=hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()
        print(seed, key, *receipts, 'repeated' if seed>=106201 else 'single')

if __name__=='__main__':
    main()
