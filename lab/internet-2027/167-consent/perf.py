"""Small ordered A/B/C measurement; loaded system and debug binaries, not a scalability claim."""
import argparse,json,os,pathlib,subprocess,tempfile,time
from campaign import cli,host,journal,ordinary,counts
def main(a):
    stock,engine,server=[getattr(a,k).resolve() for k in ('stock','engine','server')]
    for i,seed in enumerate(a.seeds):
        with tempfile.TemporaryDirectory(prefix='r6-167-cost-') as td:
            d=pathlib.Path(td);metrics={};journals={}
            order=[('stock',stock),('off',engine),('protected',engine)];order=order[i%3:]+order[:i%3]
            for k,bin in order:
                db=d/(k+'.db');cli(bin,'new','--db',db,'--residents',16,'--seed',seed)
                if k=='protected':
                    with host(server,db) as c:
                        c.write(dict(world=c.state(True)['world'],expected=0,request_id='perf',change={'op':'publish','text':'Вымышленный документ о саде','policy':{'audience':'private','expires':10080,'reuse':False}}))
                before=time.perf_counter()
                proc=subprocess.Popen([str(bin),'run','--db',str(db),'--days','7','--mind','mock'],stdout=subprocess.DEVNULL)
                _,status,usage=os.wait4(proc.pid,0)
                proc.returncode=os.waitstatus_to_exitcode(status);assert proc.returncode==0
                elapsed=round(time.perf_counter()-before,5);rss=usage.ru_maxrss
                journals[k]=ordinary(journal(db));metrics[k]=dict(elapsed_s=float(elapsed),maxrss_kib=int(rss),bytes=db.stat().st_size,**counts(journals[k]))
            print(json.dumps(dict(seed=seed,order=[k for k,_ in order],off_journal_equal=journals['stock']==journals['off'],active_ordinary_equal=journals['stock']==journals['protected'],metrics=metrics)),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('stock','engine','server'):p.add_argument('--'+k,type=pathlib.Path,required=True)
    p.add_argument('--seeds',nargs='+',type=int,required=True);main(p.parse_args())
