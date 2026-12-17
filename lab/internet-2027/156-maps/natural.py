"""Observation without FoundBusiness injection, edits, ratings or third parties."""
import argparse
from pathlib import Path
from desktop import create, desktop, digest
import tempfile, json

def observe(binary, seed):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        with desktop(binary,root,True) as (call,_,_):
            world,db=create(call,root,seed)
            call('/api/run',dict(days=30))
            before=digest(db)
            state=call('/api/world')
            cards={}
            known=0
            for city in ['kyiv','warsaw']:
                view=call('/app/api/maps',dict(op='view',world_id=world,city=city))
                assert view['revision']==before[0]
                cards[city]=len(view['points'])
                for v in view['points']:
                    company=next(b for b in state['businesses'] if b['id']==v['business'])
                    assert company['name']==v['name'] and company['city']==city and company['open']
                    assert not v['source_seq'] and v['hours']==v['open_now']==None
                    if v['district'] is not None:
                        assert company['district']==v['district']
                        known+=1
            assert digest(db)==before
            assert digest(db,"kind='map_v1'")[0]==0
            print(json.dumps(dict(seed=seed,days=30,residents=80,world=world,events=before[0],
              businesses=len(state['businesses']),cards=cards,district_known=known,map_writes=0)),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('binary')
    ap.add_argument('--seeds',nargs='+',type=int,default=[156201,156202,156203])
    a=ap.parse_args()
    for seed in a.seeds:
        observe(a.binary,seed)
