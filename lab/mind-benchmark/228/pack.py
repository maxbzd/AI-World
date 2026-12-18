"""Three offline stage packages. Trust this Git revision, not an archive's own claims."""
import argparse,hashlib,json,os,signal,subprocess,sys,tempfile,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
def need(x,s):
    if not x:raise ValueError(s)
def sha(b):return hashlib.sha256(b).hexdigest()
def manifest(stage):
    a=json.loads((HERE/'package-manifest.json').read_bytes())['stages'][stage]
    b=(HERE/a['manifest']).read_bytes();need(sha(b)==a['sha256'],'stage manifest digest')
    m=json.loads(b);need(m['stage']==stage and len(m['files'])==a['files'],'stage identity');return m,b
def content(b,m,k):
    need(len(b)==m['bytes'] and sha(b)==m['sha256'],'content mismatch: '+k);return b
def build(stage,repo,archive,reader=None):
    m,b=manifest(stage)
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        part=Path(tmp)/'part'
        with zipfile.ZipFile(part,'x',zipfile.ZIP_DEFLATED) as z:
            for n,v in sorted(dict(m['files'],**{'stage.json':None}).items()):
                d=b if v is None else (HERE/v['local']).read_bytes() if 'local' in v else (reader(v) if reader else subprocess.check_output(['git','-C',str(repo),'show',v['commit']+':'+v['path']], env=dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_TERMINAL_PROMPT='0')))
                if v:content(d,v,n)
                i=zipfile.ZipInfo(n,(1980,1,1,0,0,0));i.external_attr=0o100644<<16;i.compress_type=zipfile.ZIP_DEFLATED
                z.writestr(i,d)
        os.link(part,archive) # refuse replacement even in a race
def unpack(stage,archive,dest):
    m,b=manifest(stage);need(archive.is_file() and not archive.is_symlink() and archive.stat().st_size<=16*1024**2,'archive type/limit')
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist();need(len(entries)==len(m['files'])+1 and set(z.namelist())==set(m['files'])|{'stage.json'},'unexpected/missing/duplicate file')
        for i in entries:
            n=i.filename;need(i.file_size==(len(b) if n=='stage.json' else m['files'][n]['bytes']),'file size')
            need(i.external_attr>>16==0o100644 and i.compress_type in (0,8) and not i.flag_bits&1,'entry type')
            d=z.read(i)
            if n=='stage.json':need(d==b,'wrong manifest');continue
            content(d,m['files'][n],n)
            # Names come exclusively from the externally pinned manifest.
            p=dest/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(d)
def timed(argv,root,limit,env,logs):
    with logs.open('x') as f:
        proc=subprocess.Popen(list(map(str,argv)),cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
        try:rc=proc.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid,signal.SIGKILL);proc.wait();raise TimeoutError('stage deadline')
        need(rc==0,'stage process exit '+str(rc)+': '+logs.name)
def run(a):
    out=a.out.resolve();need(not out.exists(),'output exists');need(0<a.seconds<=1800,'CPU budget')
    out.mkdir()
    with tempfile.TemporaryDirectory(dir=out) as t:
        d=Path(t);unpack(a.stage,a.archive,d)
        env={k:v for k,v in os.environ.items() if k in ('PATH','LANG','LC_ALL','PYTHONPATH','LD_LIBRARY_PATH')}
        env.update(HOME=t,PYTHONDONTWRITEBYTECODE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1',CUDA_VISIBLE_DEVICES='',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',TOKENIZERS_PARALLELISM='false',NO_PROXY='localhost,127.0.0.1',HTTPS_PROXY='http://127.0.0.1:9',HTTP_PROXY='http://127.0.0.1:9',ALL_PROXY='http://127.0.0.1:9')
        P=a.python.resolve() if a.python else Path(sys.executable)
        if a.stage=='selection':
            need(a.snapshots,'need --snapshots')
            cmd=[P,'-B',d/'src/run.py','--inputs',d/'inputs','--snapshots',a.snapshots.resolve(),'--out',out/'selection']
        elif a.stage=='training':
            need(a.snapshots,'need --snapshots')
            cmd=[P,'-B',d/'src/probe.py','--inputs',d/'inputs','--snapshots',a.snapshots.resolve(),'--index',a.profile,'--out',out/'training']
        else:
            need(a.game and a.game_home,'need --game and --game-home')
            cmd=[P,'-B',d/'entry/evaluate228.py',d,out,a.game.resolve(),a.game_home.resolve()]
        timed(cmd,d,a.seconds,env,out/'stage.log')
        if a.stage=='training':
            need((out/'training/report.json').read_bytes()==(d/f'src/evidence/profile-{a.profile}.json').read_bytes(),'mini training differs from published #227')
        if a.stage=='selection':
            x=json.loads((out/'selection/summary.json').read_bytes());need(x['planned']==x['primary']==120 and not x['cloud_admission'],'incomplete plan')
        (out/'receipt.json').write_text(json.dumps({'stage':a.stage,'archive_sha256':sha(a.archive.read_bytes()),'exit':0,'cloud':False,'target_quality_measured':False})+'\n')
def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['build','run','verify']);p.add_argument('stage',choices=['selection','training','evaluation']);p.add_argument('archive',type=Path)
    for k in ['repo','sources','out','python','snapshots','game','game-home']:p.add_argument('--'+k,type=Path)
    p.add_argument('--seconds',type=int,default=300);p.add_argument('--profile',type=int,choices=range(4),default=0)
    a=p.parse_args();a.archive=a.archive.resolve()
    if a.action=='build':
        need(bool(a.repo)!=bool(a.sources),'choose --repo OR --sources')
        def source(v):
            p=a.sources.resolve()/v['commit']/v['path']
            need(p.resolve()==p and p.is_file() and p.stat().st_size==v['bytes'],'source type/size')
            return p.read_bytes()
        build(a.stage,a.repo,a.archive,source if a.sources else None)
    elif a.action=='verify':
        with tempfile.TemporaryDirectory() as t:unpack(a.stage,a.archive,Path(t))
    else:need(a.out,'need --out');run(a)
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,RuntimeError,TimeoutError,subprocess.SubprocessError,zipfile.BadZipFile) as e:sys.exit('rejected: '+str(e))
