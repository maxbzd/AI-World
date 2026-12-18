"""Isolated, CPU-only primary generation. No model code, remote service or game actions."""
import argparse, datetime, hashlib, http.client, json, os, resource, secrets, signal, socket, subprocess, time
from contextlib import contextmanager
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE='cdbee75f17c01a7cc42f958dc650907174af0554'
QUANT='a06e946bb6b655725eafa393f4a9745d460374c9'
WEIGHT='3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597'
RUNNER='6945e52d64d6efd1290d28e37761dac3fd474ff1ce38ebda6ba3e5f34e4e9a70'
REFS="75a94b29888bfe7e64c5f983b9ed23d739dd917a385fd051db8ab38d71f3e5d6"
PUBLIC='4c9de4edc96a4d19c3b2e8f92c6891175d8573cca578d628a98e54769a812a28'
RUN_ID='open234-q4-free-v1'
METHOD='Qwen3-4B-Instruct-2507.Q4_K_M@free'
FREE='Answer the resident in their language. Use any natural wording; do not claim an action has happened.'
def canonical(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))
def checked_pairs(items):
    out=dict(items)
    if len(out)!=len(items):raise ValueError('duplicate keys')
    return out
def load(s):return json.loads(s,object_pairs_hook=checked_pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('nonfinite')))
def rows(p):return [load(l) for l in p.read_text().splitlines()]
def sh(b):return hashlib.sha256(b).hexdigest()
def filehash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify_file(p,size,digest):
    if p.is_symlink() or not p.is_file():raise ValueError('missing or redirected file: '+p.name)
    if p.stat().st_size!=size or filehash(p)!=digest:raise ValueError('file size or hash mismatch: '+p.name)
def prompt(r,ref):
    user=canonical({k:r[k] for k in ('observation','allowed_tools')})
    txt='<|im_start|>system\n'+FREE+'<|im_end|>\n<|im_start|>user\n'+user+'<|im_end|>\n<|im_start|>assistant\n'
    if (r['case_id'],sh(user.encode()),sh(txt.encode()))!=(ref['case_id'],ref['input_sha256'],ref['prompt_sha256']):raise ValueError('changed #209 input/template')
    return txt
def check_tokens(tok,ref):
    if len(tok)!=ref['tokens'] or sh(canonical(tok).encode())!=ref['token_ids_sha256'] or any(type(i)!=int for i in tok):raise ValueError('tokenizer substitution')
    if len(tok)+96>2048:raise ValueError('context over budget')
def planned(r):return dict(run_id=RUN_ID,case_id=r['case_id'],method_id=METHOD,repeat=0,seed=209,world_id=r['world_ref'],budget_id='cpu-q4-b7300-free-2048-96-60-2t',revision=QUANT,actor='real_model',adapter_sha256=None,environment='lab')
def record(p,status,raw,out,ms):return dict(**{k:p[k] for k in ('run_id','case_id','method_id','repeat','seed','actor','adapter_sha256','environment')},attempt_id='primary234-'+p['case_id'],model_revision=p['revision'],status=status,raw_output=raw,output=out,latency_ms=ms,fallback_for=None,event_refs=[],cost={'minor':0,'currency':'USD'})
def classify(raw,stop):
    if not isinstance(raw,str) or any(x in raw.lower() for x in ('<think','</think','<analysis','</analysis','<|')):return 'invalid',None,None
    if stop!='eos' or not raw.strip():return 'invalid',raw,None
    try:
        v=load(raw)
        if not isinstance(v,dict) or set(v)!={'intent','first_step','rationale','abstain'} or type(v['abstain'])!=bool or not all(type(v[k])==str and 0<len(v[k].strip()) and len(v[k])<=2000 for k in ('intent','first_step','rationale')):raise ValueError()
    except (RecursionError, ValueError):return 'invalid',raw,None
    return ('abstained' if v['abstain'] else 'ok'),raw,v
def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def publish(p,b):
    # No replacement of primary evidence; write, fsync, then hard-link atomically.
    tmp=p.with_name('.'+p.name+'.'+secrets.token_hex(4))
    with tmp.open('xb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    try:
        os.link(tmp,p)
        fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:tmp.unlink()
def wr(p,x):publish(p,(canonical(x)+'\n').encode())
def lines(p,x):
    b=''.join(canonical(v)+'\n' for v in x).encode()
    if p.exists():
        if p.read_bytes()!=b:raise ValueError('existing artifact changed: '+p.name)
    else:publish(p,b)
def call(port,key,path,data=None,timeout=60):
    cn=http.client.HTTPConnection('127.0.0.1',port,timeout=timeout)
    try:
        cn.request('POST' if data is not None else 'GET',path,canonical(data).encode() if data is not None else None,{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        r=cn.getresponse();b=r.read(131073)
        if len(b)>131072:raise ValueError('response too large')
        if r.status!=200:raise ValueError('HTTP '+str(r.status))
        return load(b)
    finally:cn.close()
@contextmanager
def deadline(seconds):
    def timeout(*_):raise TimeoutError('wall deadline')
    old=signal.signal(signal.SIGALRM,timeout);signal.setitimer(signal.ITIMER_REAL,seconds)
    try:yield
    finally:signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,old)
def resident_rss(pid):
    try:
        line=next(l for l in Path('/proc',str(pid),'status').read_text().splitlines() if l.startswith('VmHWM:'))
        return int(line.split()[1])
    except (StopIteration,OSError):return None
def run(server,weights,out):
    verify_file(weights,2497281120,WEIGHT)
    if filehash(server)!=RUNNER:raise ValueError('runner mismatch (use entire verified b7300 Linux archive)')
    verify_file(HERE/'public.jsonl',3390,PUBLIC)
    if filehash(HERE/'refs209.json')!=REFS:raise ValueError('changed #209 tokenizer references')
    fixtures=rows(HERE/'public.jsonl');refs=load((HERE/'refs209.json').read_text())
    if len(fixtures)!=12 or len(refs)!=12:raise ValueError("incomplete corpus")
    prompts=[prompt(r,ref) for r,ref in zip(fixtures,refs)]
    plan=[planned(r) for r in fixtures]
    out.mkdir(parents=True,exist_ok=True)
    lines(out/'plan.jsonl',plan)
    # Before dispatch, persist an exclusive intent. An unresolved intent is not
    # permission to generate again. On crash, reconcile instead of repeating.
    missing=pending(out,plan)
    if missing:
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        key=secrets.token_hex(32);pid=None;start=time.monotonic();load_ms=None
        try:
            args=[str(server),'--offline','--no-webui','--no-warmup','--host','127.0.0.1','--port',str(port),'--api-key',key,'-m',str(weights),'-ngl','0','-t','2','-tb','2','-np','1','-c','2048','-b','128','-ub','128']
            pid=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={'PATH':os.defpath,'LC_ALL':'C','HOME':str(out),'OMP_NUM_THREADS':'2','HF_HUB_OFFLINE':'1'},start_new_session=True)
            with deadline(60):
                while True:
                    if pid.poll() is not None:raise RuntimeError('server startup failed: '+str(pid.returncode))
                    try:
                        if call(port,key,'/health',timeout=1)['status']=='ok':break
                    except (OSError,ValueError):pass
                    time.sleep(.15)
            load_ms=round((time.monotonic()-start)*1000,2)
            token_ids=[]
            for txt,ref in zip(prompts,refs):
                ids=call(port,key,'/tokenize',{'content':txt,'add_special':False,'parse_special':True})['tokens'];check_tokens(ids,ref);token_ids.append(ids)
            for p,ids in zip(plan,token_ids):
                cid=p['case_id'];done=out/(cid+'.done')
                if done.exists():continue
                wr(out/(cid+'.intent'),{'case_id':cid,'run_id':RUN_ID,'plan_sha256':sh(canonical(p).encode()),'utc':stamp()})
                start=time.monotonic();tag='unknown';tokens=None;timings=None;at=stamp()
                try:
                    with deadline(60):
                        rsp=call(port,key,'/completion',{'prompt':ids,'seed':209,'n_predict':96,'temperature':0,'cache_prompt':False,'stream':False,'return_tokens':False,'ignore_eos':False})
                    tag=rsp['stop_type'];tokens=rsp['tokens_predicted']
                    if rsp['truncated'] or not rsp['stop'] or type(tokens)!=int or not 0<=tokens<=96 or tag not in ('limit','eos','word'):raise ValueError('unreliable completion')
                    status,raw,decoded=classify(rsp['content'],tag);timings={k:rsp['timings'].get(k) for k in ('prompt_n','prompt_ms','predicted_n','predicted_ms')}
                except TimeoutError:tag='timeout';status='timeout';raw=decoded=None
                except (ValueError,KeyError,OSError,TypeError) as ex:tag='transport_or_response_error:'+type(ex).__name__;status='error';raw=decoded=None
                ms=round((time.monotonic()-start)*1000,3)
                wr(done,{'attempt':record(p,status,raw,decoded,ms),'trace':{'case_id':cid,'utc':at,'stop':tag,'predicted_tokens':tokens,'timings':timings,'load_ms_this_session':load_ms,'server_peak_rss_kib':resident_rss(pid.pid),'input_tokens':len(ids)}})
                print(cid,tag,status,ms,flush=True)
                if status in ('timeout','error'):break # stop server; no more requests in ambiguous session
        finally:
            if pid is not None and pid.poll() is None:
                pid.terminate()
                try:pid.wait(4)
                except subprocess.TimeoutExpired:pid.kill();pid.wait()
    finalize(out,plan)
def check_receipt(p,x,intent):
    a=x['attempt'];t=x['trace'];cid=p['case_id']
    if intent.get('run_id')!=p['run_id'] or intent.get('case_id')!=cid or intent.get('plan_sha256')!=sh(canonical(p).encode()) or t['case_id']!=cid:raise ValueError('receipt/intent mismatch')
    if t['stop']=='timeout':status,raw,v='timeout',None,None
    elif t['stop'].startswith('transport_or_response_error:'):status,raw,v='error',None,None
    elif t['stop'] in ('eos','limit','word'):status,raw,v=classify(a['raw_output'],t['stop'])
    else:raise ValueError('unknown stop reason')
    if type(a['latency_ms']) not in (int,float) or a['latency_ms']<0 or a!=record(p,status,raw,v,a['latency_ms']):raise ValueError('receipt content/classification mismatch')
def pending(out,plan):
    missing=[]
    for p in plan:
        cid=p['case_id'];done=out/(cid+'.done');intent=out/(cid+'.intent')
        if done.exists():
            if not intent.is_file():raise ValueError('missing intent')
            check_receipt(p,load(done.read_text()),load(intent.read_text()))
        elif intent.exists():raise ValueError('ambiguous prior request: '+cid)
        else:missing.append(p)
    return missing
def finalize(out,plan):
    records=[]
    for p in plan:
        f=out/(p['case_id']+'.done')
        if not f.exists():continue
        x=load(f.read_text());a=x['attempt'];intent=load((out/(p['case_id']+'.intent')).read_text())
        check_receipt(p,x,intent)
        records.append(x)
    if len(records)!=len(plan):raise ValueError('incomplete; keep receipts and resume only unstarted cases')
    lines(out/'attempts.jsonl',[v['attempt'] for v in records]);lines(out/'trace.jsonl',[v['trace'] for v in records])
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('server',type=Path);ap.add_argument('weights',type=Path);ap.add_argument('out',type=Path)
    a=ap.parse_args();run(a.server.resolve(),a.weights.resolve(),a.out.resolve())
