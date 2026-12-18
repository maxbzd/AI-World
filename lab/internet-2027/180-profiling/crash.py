"""Replay after an actual forced stop of *our own* disposable simulator process."""
import argparse, contextlib, json, os, pathlib, shutil, sqlite3, subprocess, tempfile, time
from campaign import digest, require_equal
def main(stock,bench,scratch,seed,with_judge):
    stock,bench=stock.resolve(),bench.resolve()
    with tempfile.TemporaryDirectory(prefix='kill180-',dir=scratch) as td:
        root=pathlib.Path(td); initial=root/'initial.db'
        base_env={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
        subprocess.run([stock,'new','--db',initial,'--residents','150','--seed',str(seed)],env=base_env,check=True,stdout=subprocess.DEVNULL)
        states=[]; cases={}
        for label in ('intact','interrupt-off','interrupt-on'):
            d=root/label;d.mkdir();(d/'.profiling180-disposable').write_text('disposable\n')
            db=d/'sample.db';shutil.copyfile(initial,db)
            env={**base_env,'AIWORLD_PROFILE180':str(int(label.endswith('-on'))),
                 'AIWORLD_JUDGE180':str(int(with_judge and label.endswith('-on')))}
            def cmd(days):
                return [bench,'--db',db,'--seed',str(seed),'--people','150','--days',str(days)]
            at=0; after=None
            if label.startswith('interrupt'):
                # Follow the real committed clock from a separate read-only SQLite
                # connection. Do not patch the database or inject an in-process failure.
                with subprocess.Popen(cmd(14),env=env,stdout=subprocess.DEVNULL) as child:
                    try:
                        end=time.monotonic()+60
                        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=1)) as observer:
                            while time.monotonic()<end:
                                if child.poll() is not None: raise ValueError('child exited before interrupt')
                                now=int(observer.execute("select value from meta where key='now'").fetchone()[0])
                                if now>=3*1440: break
                                time.sleep(.002)
                            else: raise TimeoutError('no third committed day')
                        child.kill();child.wait(timeout=10)
                        if child.returncode!=-9: raise ValueError(f'expected own SIGKILL not {child.returncode}')
                    finally:
                        if child.poll() is None: child.kill();child.wait(timeout=10)
                recovered=digest(db); at=recovered['now']//1440
                if not 3<=at<14 or recovered['now']%1440: raise ValueError('unusable committed recovery point')
                after={'committed_day':at,'events_before_resume':sum(recovered['kinds'].values())}
            subprocess.run(cmd(14-at),env=env,check=True,stdout=subprocess.DEVNULL,timeout=120)
            result=digest(db);states.append(result);cases[label]={'recovery':after,'state':result}
        require_equal(states)
        print(json.dumps({'seed':seed,'people':150,'days':14,'judge_in_interrupted_on':with_judge,'status':'equal','cases':cases},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['stock','bench','scratch']: p.add_argument('--'+k,required=True,type=pathlib.Path)
    p.add_argument('--seed',type=int,default=180372)
    p.add_argument('--with-judge',action='store_true')
    a=p.parse_args();main(a.stock,a.bench,a.scratch,a.seed,a.with_judge)
