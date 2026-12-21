"""Pre-registered natural 84-day stock/ON comparison (EXTENDED-PROTOCOL.md).
Run from the repository root: python EXTENDED/extended.py STOCK CANDIDATE NEW_DIR.
"""
import json,pathlib,sys
import cohort
from recount import open_snapshot,scan
def paired_change(stock, on, seq):
    def rows(path):
        db=open_snapshot(path)
        for n,t,k,i,payload in db.execute("select seq,t,kind,subject,payload from events where seq<=? order by seq",(seq,)):
            e=json.loads(payload)
            for a in e.get('actions',[]):a.pop('culture',None)
            yield n,t,k,i,e
    left=list(rows(stock));right=list(rows(on))
    assert len(left)==len(right)==seq
    same=sum(x==y for x,y in zip(left[:-1],right[:-1]))
    def at(row):
        return dict(seq=row[0],minute=row[1],kind=row[2],subject=row[3],intent=row[4].get('intent'),
                    actions=[dict(primitive=v['primitive'],minutes=v['minutes']) for v in row[4].get('actions',[])])
    return dict(before=seq-1,matching_before=same,stock=at(left[-1]),on=at(right[-1]))
if __name__=='__main__':
    stock,on=[str(pathlib.Path(q).resolve()) for q in sys.argv[1:3]]
    out=pathlib.Path(sys.argv[3]).resolve();out.mkdir()
    for seed in (175301,175302,175303):
        cohort.seed=seed
        a=cohort.launch(stock,str(out/f'{seed}-stock.sqlite'),False,[84])
        db=out/f'{seed}-on.sqlite';b=cohort.launch(on,str(db),True,[84])
        done,roots=scan(db)
        assert len(done)==b['tags'].get('adopt',0)
        changes=[paired_change(out/f'{seed}-stock.sqlite',db,r['seq']) for r in done]
        print(json.dumps(dict(seed=seed,stock=a,on=b,actual_sessions=done,origins=len(roots),paired=changes)),flush=True)
