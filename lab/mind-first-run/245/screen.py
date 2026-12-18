"""Run once on a permitted local Linux CPU; stdlib, fixed inputs, no remote service."""
import argparse, hashlib, json, math, os, resource, secrets, shutil, signal, socket, subprocess, sys, tarfile, time
from collections import defaultdict
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
PUBLIC="409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08"
DIGEST={"up234.py":"f1f53e031210d562f0fc70a111a9e568cc8638e5c6f41666df2d8ce303b77a31","pack203.py":"e3f3c040e6b8bb5814e27ce4f31468af70fe4616a1681abbc329224cfb71bb81","rule209.py":"bdd7edf6022317cc0815c15e5d66dbf9714476c48aadfc7188b3ce02bc71def9"}
SYSTEM="In the resident's language, suggest their intended outcome, first feasible step and brief reason. Respect their limits. Do not claim an action already happened."
def digest(f):
    with f.open("rb") as h:return hashlib.file_digest(h,"sha256").hexdigest()
def module(src,n):
    path=src/(n+".py")
    if digest(path)!=DIGEST[n+".py"]:raise ValueError(n+" changed")
    spec=spec_from_file_location(n,path);m=module_from_spec(spec);spec.loader.exec_module(m);return m
def order(rows):
    groups=defaultdict(dict)
    for x in rows:
        key=x['language'],x['variant']
        if key in groups[x['family_id']]:raise ValueError("duplicate condition")
        groups[x['family_id']][key]=x
    if len(groups)!=48 or len({x['case_id'] for x in rows})!=192:raise ValueError("bad plan")
    return [groups[f][(l,v)] for i,f in enumerate(sorted(groups)) for l in ('ru','uk') for v in ('ba' if i%2 else 'ab')]
def render(row,canonical):
    user=canonical({k:row[k] for k in ('observation','allowed_tools')})
    if '<|' in user:raise ValueError("special token injection")
    return '<|im_start|>system\n'+SYSTEM+'<|im_end|>\n<|im_start|>user\n'+user+'<|im_end|>\n<|im_start|>assistant\n'
def verify_archive(archive,folder):
    if digest(archive)!='f4c4c9a7e69da3cedf9fc5ab7c261b1765a6dbc8b0a5f1913e7d08021cfe1887':raise ValueError('archive mismatch')
    # Trust local sibling libraries only if byte-identical to pinned archive.
    with tarfile.open(archive) as t:
        members={Path(m.name).name:m for m in t if m.isfile()}
        for p in [*folder.glob('*.so*'),folder/'llama-server']:
            if p.resolve().parent!=folder.resolve() or p.resolve().name not in members:raise ValueError('unverified runtime file '+p.name)
            with t.extractfile(members[p.resolve().name]) as s:
                if hashlib.file_digest(s,'sha256').hexdigest()!=digest(p):raise ValueError('library mismatch')
def run(src,server,weight,archive,out):
    u=module(src,'up234');r203=module(src,'pack203');r209=module(src,'rule209')
    if digest(src/'public.jsonl')!=PUBLIC:raise ValueError('public input changed')
    rows=order(u.rows(src/'public.jsonl'))
    if digest(weight)!=u.WEIGHT or digest(server)!=u.RUNNER:raise ValueError('incorrect runtime/model')
    verify_archive(archive,server.parent)
    avail=int(next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')).split()[1])
    if avail<2.8*1024**2 or shutil.disk_usage(out.parent).free<50*1024**2:raise ValueError('resource gate')
    if any(p.read_text().strip()=='llama-server' for p in Path('/proc').glob('[0-9]*/comm') if p.exists()):raise ValueError('another llama server is active')
    out.mkdir(exist_ok=False) # never rerun a partial or completed output directory
    u.lines(out/'plan.jsonl',[dict(case_id=x['case_id'],seed=23001,prompt_sha256=u.sh(render(x,u.canonical).encode())) for x in rows])
    rules=[]
    for x in rows:
        for label,func in [('rules203',lambda:r203.rules(x['observation'])),('diagnostic209',lambda:r209.propose({k:x[k] for k in ('observation','allowed_tools')}))]:
            st=time.monotonic_ns()
            try:v=func();err=None
            except (IndexError,StopIteration,TypeError,ValueError,AttributeError) as e:v=None;err=type(e).__name__
            rules.append(dict(case_id=x['case_id'],method=label,actor='rules',fallback_for=None,response=v,error=err,latency_ms=(time.monotonic_ns()-st)/1e6))
    u.lines(out/'rules.jsonl',rules)
    start=time.monotonic()
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    key=secrets.token_hex(32)
    proc=subprocess.Popen([str(server),'--offline','--no-webui','--no-warmup','--host','127.0.0.1','--port',str(port),'--api-key',key,'-m',str(weight),'-ngl','0','-t','2','-tb','2','-np','1','-c','2048','-b','128','-ub','128'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={'PATH':os.defpath,'LC_ALL':'C','HF_HUB_OFFLINE':'1','HOME':str(out),'OMP_NUM_THREADS':'2'})
    try:
        with u.deadline(60):
            while True:
                if proc.poll() is not None:raise RuntimeError('startup failed')
                try:
                    if u.call(port,key,'/health',timeout=1)['status']=='ok':break
                except (ValueError,OSError):pass
                time.sleep(.2)
        load_ms=round((time.monotonic()-start)*1000,3)
        with (out/'model.jsonl').open('x',encoding='utf-8') as raw:
            for x in rows:
                if time.monotonic()-start+62>=2700:break
                cid=x['case_id'];t0=time.monotonic();txt=render(x,u.canonical)
                u.wr(out/(cid+'.intent'),dict(case_id=cid,prompt_sha256=u.sh(txt.encode()),utc=u.stamp()))
                err=nt=stop=text=ids_hash=None
                try:
                    with u.deadline(60):
                        ids=u.call(port,key,'/tokenize',{'content':txt,'add_special':False,'parse_special':True})['tokens']
                        if len(ids)+96>2048 or not all(type(i)==int for i in ids):raise ValueError('token budget')
                        ids_hash=u.sh(u.canonical(ids).encode())
                        rsp=u.call(port,key,'/completion',dict(prompt=ids,seed=23001,n_predict=96,temperature=0,cache_prompt=False,stream=False,return_tokens=False,ignore_eos=False))
                        stop,nt=rsp['stop_type'],rsp['tokens_predicted']
                        if rsp['truncated'] or not rsp['stop'] or stop not in ('eos','limit','word') or type(nt)!=int or not 0<=nt<=96:raise ValueError('unexpected stop')
                        text=rsp['content']
                        if not isinstance(text,str) or any(tag in text.lower() for tag in ('<think','</think','<analysis','</analysis','<|')):text=None;raise ValueError('non-public output')
                except (ValueError,KeyError,TypeError,OSError,TimeoutError) as e:err=type(e).__name__;text=None
                d=dict(case_id=cid,actor='real_model',method='qwen3-4b-2507-q4km',fallback_for=None,repeat=0,seed=23001,raw=text,stop=stop,tokens=nt,error=err,latency_ms=round((time.monotonic()-t0)*1000,3),token_ids_sha256=ids_hash,rss_kib=u.resident_rss(proc.pid))
                raw.write(u.canonical(d)+'\n');raw.flush();os.fsync(raw.fileno())
                if err:break
    finally:
        pre_cleanup_exit=proc.poll()
        proc.terminate()
        try:proc.wait(4)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
        u.wr(out/'elapsed.json',dict(wall_s=round(time.monotonic()-start,3),load_ms=locals().get('load_ms'),available_at_start_kib=avail,cost_usd=0,server_exit_before_cleanup=pre_cleanup_exit))
    require_complete(u.rows(out/'model.jsonl'),rows)
def require_complete(attempts,rows):
    if [a['case_id'] for a in attempts]!=[x['case_id'] for x in rows] or any(a.get('error') or not isinstance(a.get('raw'),str) or not a['raw'].strip() for a in attempts):
        raise SystemExit('INCOMPLETE: first attempts retained; do not retry this screen')
if __name__=='__main__':
    if len(sys.argv)!=6:raise SystemExit('screen.py PINNED_SOURCES LLAMA_SERVER GGUF VERIFIED_ARCHIVE NEW_OUTPUT')
    run(*(Path(v).resolve() for v in sys.argv[1:]))
