"""Linux headless *real Desktop* API, actual pinned #72 B+W and #99 snapshot.
No renderer, Windows installer, external accounts or paid model calls.
"""
import argparse,contextlib,json,os,pathlib,socket,subprocess,tempfile,time
from joint import B72,P72,stage,view,load

def stage_desktop(src,dst):
    stage(src,dst)
    lib='server/src/lib.rs'
    if (dst/lib).read_text()!=view(src,B72,lib):
        raise ValueError('W preimage differs; never overwrite unrelated server work')
    for f in [lib,'server/src/run_tests.rs']:
        (dst/f).write_text(view(src,P72,f))
@contextlib.contextmanager
def app(reader,exe,home,profile,j):
    profile.mkdir(exist_ok=True)
    with socket.socket() as s: s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
    env=dict(AIWORLD_HOME=str(home),AIWORLD_SOCIAL='OFF',AIWORLD_JUDGE180=str(j),AIWORLD_PROFILE180='1',
             HOME=str(profile),PATH=os.defpath,TOKIO_WORKER_THREADS='2')
    with subprocess.Popen([exe,'--data',profile,'--port',str(port),'--no-browser'],cwd=home,env=env,
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as p:
        try:
            c=reader.Client(port,profile,p.pid)
            for _ in range(150):
                if p.poll() is not None: raise RuntimeError('Desktop exited')
                try: state=c('/app/api/state'); break
                except OSError: time.sleep(.05)
            else: raise TimeoutError('no Desktop')
            reader.require(state['data_dir']==str(profile) and state['preview'] and not state['check_updates']
                           and state['mode']=='mock' and not state['keys'],'wrong instance/policy')
            yield c
        finally:
            if p.poll() is None: p.terminate();p.wait(timeout=10)
def check(tree,bin,seed):
    reader=load('reader99',tree/'reader99.py')
    out={}
    with tempfile.TemporaryDirectory(prefix='desktop180-') as td:
        for j in (0,1):
            d=pathlib.Path(td)/str(j); stats=[]
            with app(reader,bin,tree,d,j) as client:
                wid=client.create(seed)
                initial=reader.snapshot(client,wid,seed,0)
                t=time.perf_counter_ns(); client('/api/run',{'days':7}); stats.append((time.perf_counter_ns()-t)//1000)
                first=reader.snapshot(client,wid,seed,7*1440)
            with app(reader,bin,tree,d,j) as client:
                t=time.perf_counter_ns(); client.reopen(wid); open_us=(time.perf_counter_ns()-t)//1000
                if reader.snapshot(client,wid,seed,7*1440)!=first: raise ValueError('world changed on reopen')
                t=time.perf_counter_ns(); client('/api/run',{'days':7}); stats.append((time.perf_counter_ns()-t)//1000)
                last=reader.snapshot(client,wid,seed,14*1440)
                peak=client.peak_kib()
            out[str(j)]=dict(initial=initial,first=first,last=last,week_us=stats,reopen_us=open_us,peak_kib=peak)
        for k in ('initial','first','last'):
            if out['0'][k]!=out['1'][k]: raise ValueError(f'Desktop state differs: {k}')
    print(json.dumps(dict(seed=seed,people=60,days=14,arms=out,scope='real local HTTP, restart, journal, wallets, not renderer/Windows',status='equal'),ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    s=sub.add_parser('stage');s.add_argument('src',type=pathlib.Path);s.add_argument('dst',type=pathlib.Path)
    v=sub.add_parser('check');v.add_argument('tree',type=pathlib.Path);v.add_argument('binary',type=pathlib.Path);v.add_argument('seed',type=int)
    a=p.parse_args()
    if a.cmd=='stage': stage_desktop(a.src.resolve(),a.dst.resolve())
    else: check(a.tree.resolve(),a.binary.resolve(),a.seed)
