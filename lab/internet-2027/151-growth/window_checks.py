"""Native operator acceptance: all eligible residents, exact stale/fork/rollback and competing submits."""
from campaign import *
from concurrent.futures import ThreadPoolExecutor
def main():
    parser=argparse.ArgumentParser()
    for k in ('stock','game','store','growth'):parser.add_argument('--'+k,type=lambda s:Path(s).resolve(),required=True)
    a=parser.parse_args()
    def summary(p):return json.loads(run(a.growth,'--db',p,'summary'))
    def window(p,v,ok=True,env=ENV):
        return run(a.growth,'--db',p,'window','--world-id',v['world_id'],'--snapshot',v['snapshot'],'--at',v['at'],'--max-minor',1000,'--confirm',ok=ok,env=env)
    with tempfile.TemporaryDirectory(prefix='growth151-window-') as tmp:
        root=Path(tmp);p=root/'w.db';other=root/'other.db'
        run(a.stock,'new','--db',p,'--residents',14,'--seed',151031)
        assert summary(p)['products']==[]
        run(a.stock,'run','--db',p,'--days',7,'--mind','mock','--parallel',0)
        seed_catalog(p,a.store)
        before=sig(p);v=summary(p);cp(p,other)
        window(other,v,False);window(p,dict(v,at=v['at']+1),False)
        window(p,v,False,dict(ENV,AIWORLD_GROWTH='0'));window(p,v,False,dict(ENV,AIWORLD_APPSTORES='0'))
        assert before==sig(p)==sig(other)
        # Two owner's intents on the same resident/day, only one charge/open. Depending on
        # interleaving the other call either replays or detects a stale decision.
        win=None
        for actor in range(4,14):
            pl=grow(p,a.growth,actor,'balanced','plan')
            if pl['ticket']:
                win=actor,pl['ticket'];break
        assert win is not None
        actor,q=win;n=len(rows(p))
        def submit(_):
            cmd=[str(a.growth),'--db',str(p),'apply','--actor',str(actor),'--policy','balanced','--max-minor','1000','--confirm']
            proc=subprocess.run(cmd,env=ENV,input=json.dumps(q),text=True,capture_output=True)
            return 'rejected_stale' if proc.returncode else json.loads(proc.stdout)['status']
        with ThreadPoolExecutor(2) as pool:answers=list(pool.map(submit,[0,1]))
        assert answers.count('committed')==1 and len(rows(p))==n+1,answers
        assert all(x in ('committed','already_committed','replayed','rejected_stale') for x in answers)
        retry=grow(p,a.growth,actor,'balanced','apply',q);assert retry['new_charge_minor']==0
        window(p,v,False);mark=summary(p);res=json.loads(window(p,mark));assert res['opens']>0
        after=sig(p);window(p,mark,False);assert after==sig(p)
        # No ledger modification by opening new process or aggregate view; never expose note/body/visitor list.
        pub=summary(p);assert after==sig(p) and pub['unique_active_30d']>0
        assert all(x not in json.dumps(pub,ensure_ascii=False) for x in ('Тестовая памятка','request_id','balance_minor','readers'))
        tamper=root/'bad.db';cp(p,tamper)
        with sqlite3.connect(tamper) as c:
            target,old=c.execute("select seq,subject from events where kind='appstores_v1' order by seq desc limit 1").fetchone()
            assert old is None   # #149 intentionally hides its subject in the public header.
            n=c.execute("update events set subject=777 where seq=? and subject is null",(target,)).rowcount
            assert n==1 and c.execute("select subject from events where seq=?",(target,)).fetchone()==(777,)
        damaged=sig(tamper);run(a.growth,'--db',tamper,'summary',ok=False);assert sig(tamper)==damaged
        # Valid #149 native game can open and continue the post-window save.
        run(a.game,'run','--db',p,'--days',7,'--mind','mock','--parallel',0)
        print(json.dumps(dict(seed=151031,simulated=True,concurrent_results=answers,charged=q['approved_minor'],event=retry['event'],first_window=res,seven_day_continuation=summary(p),read_only_denials=7),ensure_ascii=False))
if __name__=='__main__':main()
