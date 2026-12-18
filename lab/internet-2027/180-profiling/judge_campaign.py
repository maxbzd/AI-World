"""Same-format raw SHA for isolated A/P/J/PJ arms. Run in a disposable directory."""
import argparse,json,os,pathlib,shutil,subprocess,tempfile,time
from campaign import digest,require_equal
def execute(stock,candidate,scratch,n,seed,days):
    with tempfile.TemporaryDirectory(prefix='judge180-',dir=scratch) as td:
        root=pathlib.Path(td); orig=root/'initial.db'
        clean={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
        def run(exe,args,env):
            t=time.monotonic_ns();r=subprocess.run([exe,*map(str,args)],capture_output=True,text=True,env=env,check=True,timeout=600)
            return (time.monotonic_ns()-t)//1000,r.stderr
        run(stock,['new','--db',orig,'--seed',seed,'--residents',n],clean)
        cases=[('stock0',stock,0,0,0),('A0',candidate,0,0,0),('J0',candidate,0,1,0),
               ('A5',candidate,0,0,5),('P5',candidate,1,0,5),('J5',candidate,0,1,5),('PJ5',candidate,1,1,5)]
        # Rotate the same arms across sizes; do not always time a warmed candidate last.
        k={150:0,500:3,1000:5}[n]; cases=cases[k:]+cases[:k]; results={}
        for label,exe,p,j,w in cases:
            db=root/(label+'.db');shutil.copyfile(orig,db)
            env={**clean,'AIWORLD_PROFILE180':str(p),'AIWORLD_JUDGE180':str(j),'AIWORLD_PROFILE180_TIMINGS':'1'}
            us,err=run(exe,['run','--db',db,'--days',days,'--parallel',w],env)
            st=digest(db);db.unlink()
            r={'wall_us':us,'state':st}
            if label!='stock0':
                records=[l.removeprefix('PROFILE180 ') for l in err.splitlines() if l.startswith('PROFILE180 ')]
                if len(records)!=1: raise ValueError('missing stage profile')
                stages=json.loads(records[0])
                if stages['judge_view']['calls']<=0 or (stages['prefetch']['calls']>0)!=(w>0 and not p):
                    raise ValueError('wrong active path')
                r['stages']=stages
            results[label]=r
        require_equal([e['state'] for e in results.values()])
        for off,on in [('A0','J0'),('A5','J5'),('P5','PJ5')]:
            a,b=[results[x]['stages'] for x in (off,on)]
            if a['judge']['calls']!=b['judge']['calls'] or a['judge_view']['calls']<=b['judge_view']['calls']:
                raise ValueError('not the same choices or no saved projection')
        if results['stock0']['state']['now']!=days*1440:raise ValueError('wrong clock')
        return {'people':n,'seed':seed,'days':days,'status':'equal','order':[c[0] for c in cases],'runs':results}
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    for k in ('stock','candidate','scratch'):ap.add_argument('--'+k,type=pathlib.Path,required=True)
    ap.add_argument('--people',type=int,choices=[150,500,1000],required=True);ap.add_argument('--seed',type=int,required=True)
    ap.add_argument('--days',type=int,choices=[7,31],default=31);a=ap.parse_args()
    print(json.dumps(execute(a.stock.resolve(),a.candidate.resolve(),a.scratch.resolve(),a.people,a.seed,a.days),ensure_ascii=False))
