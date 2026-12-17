"""Independent reproducible local audit. Fetch exact objects before running; no fetching here."""
import argparse, ast, collections, copy, csv, hashlib, importlib.util, io, json, os
from pathlib import Path
import subprocess, sys, tempfile, time

HERE=Path(__file__).resolve().parent
PIN={202:'3ea7ee13f0ee1651f95268ff6c7475030a2e990a',203:'522d9169de703aadf66ebd86b2e2e42409e6036b',204:'30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f',205:'4dd0ffb54b90fa597e944e0b2f5dfed6a3678358',207:'5e2e90e67acb47e11261de082512ad96957df174'}
NB='AI-World-Mind.ipynb'
NBHASH='eb99fe4a87d6d83af7b8e4ad1e66eb4f6365a031bf3c8c36065d7aa48037aa00'
CASEHASH='1e19e278027fd4f20a15855edd084977b564742b86eebc5a4cfffdaa66b0beee'
def sha(b):return hashlib.sha256(b).hexdigest()
def read(n,p,rev=None):
    return subprocess.check_output(['git','--no-replace-objects','show',f'{rev or PIN[n]}:lab/mind-free/{n}/{p}'],cwd=HERE,env={**os.environ,'GIT_ALLOW_PROTOCOL':'','GIT_NO_LAZY_FETCH':'1'})
def enc(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True)+'\n').encode()
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s)
    s.loader.exec_module(m);return m
def check(ok,msg):
    if not ok: raise ValueError(msg)
def blocked(fn):
    try:fn()
    except (ValueError,TypeError,KeyError):return True
    return False

def cells(file,mode):
    hits=[]
    def hook(k,args):
        if k in ('socket.connect','socket.getaddrinfo','socket.sendto','socket.bind'):
            hits.append(k);raise RuntimeError('network disabled')
    sys.addaudithook(hook)
    nb=json.loads(Path(file).read_bytes());ns={}
    for cell in nb['cells']:
        if cell['cell_type']=='code':exec(compile(''.join(cell['source']),cell['id'],'exec'),ns)
    print('NETWORK_ATTEMPTS',len(hits));check(not hits,'network access')
def test(args):
    pre=(HERE/'prereg.json').read_bytes();check(sha(pre)==CASEHASH,'case prereg')
    nb=read(202,NB);check(sha(nb)==NBHASH,'notebook pin')
    with tempfile.TemporaryDirectory(prefix='mind206-') as d:
        root=Path(d);src=root/'source';src.mkdir();home=root/'home';home.mkdir()
        (src/NB).write_bytes(nb)
        for n,p in [(203,'pack203.py'),(207,'smoke207.py'),(202,'kernel_check.py')]:
            (src/p).write_bytes(read(n,p))
        q=json.loads(pre);m=load(src/'pack203.py','pack');s=load(src/'smoke207.py','parser')
        train=read(203,'data/train.jsonl').decode();attempts=[]
        for row in q['pairs']:
            for j,key in enumerate(['input','alternative']):
                visible=row[key];check(visible not in train and row['family'] not in train,'overlap')
                start=time.perf_counter()
                try:answer=m.rules(visible);error=None
                except (IndexError,StopIteration,TypeError,ValueError) as exc:answer=None;error=type(exc).__name__
                attempts.append(dict(case_id=f"{row['family']}-{j}",language=row['lang'],profession=row['profession'],method='rules',output=answer,error=error,latency_ms=round(1000*(time.perf_counter()-start),4)))
        mode_rows={};logs={};results={}
        for mode in ('smoke','smoke','baseline','baseline8','train'):
            out=root/mode;out.mkdir(exist_ok=True);env={'PATH':os.defpath,'HOME':str(home),'TMPDIR':str(home),'HF_HUB_OFFLINE':'1','CUDA_VISIBLE_DEVICES':'','MIND_MODE':mode,'MIND_RUN_ID':'audit206','MIND_OUTPUT_DIR':str(out),'MIND_MODEL_DIR':str(root/'absent')}
            py=args.ml_python if mode!='smoke' else sys.executable
            p=subprocess.run([py,'-BI',str(HERE/'audit.py'),'--cells',str(src/NB),mode],env=env,cwd=out,text=True,capture_output=True,check=True,timeout=120)
            check('NETWORK_ATTEMPTS 0' in p.stdout,'network guard')
            r=json.loads((out/'report.json').read_bytes())
            check(r['run_id']=='audit206' and not r['real_model_calls'] and not r['cloud_submissions'],'wrong accounting')
            keys=[(x['case_id'],x['method']) for x in r['rows']];check(len(keys)==len(set(keys)),'duplicate')
            if mode in mode_rows:check(mode_rows[mode]==r['rows'],'non-identical resumed rows')
            mode_rows[mode]=r['rows']
            if mode=='smoke':check(r['state']=='smoke_complete' and len(keys)==3,'smoke')
            else:check(r['state']=='blocked' and all(x['method']=='rules' for x in r['rows']),'no GPU')
            results[mode]={'state':r['state'],'reason':r['reason'],'recorded':len(keys),'planned':r['planned_rows'],'max_latency_ms':max([x['latency_ms'] for x in r['rows']] or [0]),'missing':r['planned_rows']-len(keys),'network_connect_attempts':0}
        if args.kernel_python:
            out=root/'kernel';out.mkdir()
            for _ in range(2):
                subprocess.run([args.kernel_python,'-BI',str(src/'kernel_check.py'),str(src/NB),str(out),'--id','audit206'],env={'PATH':os.defpath,'HOME':str(home),'TMPDIR':str(home),'HF_HUB_OFFLINE':'1'},cwd=out,stdout=subprocess.DEVNULL,check=True,timeout=120)
            rr=json.loads((out/'report.json').read_bytes());check([r['output'] for r in rr['rows']]==[r['output'] for r in mode_rows['smoke']],'kernel mismatch')
        # Local synthetic result-accounting checks. Separate transport hashes from semantic assertions.
        folder=root/'smoke';rep=json.loads((folder/'report.json').read_bytes());summ=(folder/'summary.csv').read_bytes()
        def parse(r,run='audit206'):
            b=enc(r);h={'report.json':sha(b),'summary.csv':sha(summ)}
            return s.validate(b,summ,run,h)
        initial=parse(rep);check(not initial['launch_authorization'] and initial['rules_rows']==3,'smoke')
        bad=copy.deepcopy(rep);bad['rows'][1]=bad['rows'][0]
        dupe=blocked(lambda:parse(bad));check(dupe,'duplicates accepted')
        bad=copy.deepcopy(rep);bad['rows'][0]['output']=None
        false_ok=blocked(lambda:parse(bad))
        late=blocked(lambda:parse(rep,'other-run'));check(late,'wrong run')
        check(false_ok,'invalid success still counted')
        check(s.CONTRACT_NOTEBOOK_SHA256==NBHASH and s.CONTRACT_COMMIT==PIN[202],'contract versions')
        checks={}
        for name,field,value in [('unplanned case','case_id','synthetic-new'),('different seed','seed',203),
                 ('bool seed','seed',True),('negative latency','latency_ms',-1),
                 ('wrong method','method','base'),('non-ok status','status','invalid_output')]:
            b=copy.deepcopy(rep);b['rows'][0][field]=value
            checks[name]=blocked(lambda:parse(b))
        for name,field,value in [('empty step','first_step',' '),('bad boolean','abstain',0),
                 ('too long','intent','a'*2001),('missing rationale','rationale',None)]:
            b=copy.deepcopy(rep);b['rows'][0]['output'][field]=value;checks[name]=blocked(lambda:parse(b))
        for name in ['short cohort','excess cohort']:
            b=copy.deepcopy(rep)
            if name=='short cohort':b['rows'].pop()
            else:b['rows'].append(copy.deepcopy(b['rows'][0]))
            b['planned_rows']=len(b['rows']);checks[name]=blocked(lambda:parse(b))
        check(all(checks.values()),'negative control accepted')
        b=copy.deepcopy(rep);b['rows'].reverse()
        reordered=parse(b)
        check(not reordered['launch_authorization'],'reordered authorization')
        check(not initial['launch_authorization'] and initial['quality']=='not measured','unexpected admission')
        metadata={'pins':PIN,'notebook_sha256':NBHASH,'prereg_sha256':CASEHASH,'case_attempts':attempts,'modes':results,'kernel_double_run':bool(args.kernel_python),'report_validation':{'genuine_rules_smoke':True,'duplicate_rejected':dupe,'empty_success_rejected':false_ok,'late_report_rejected':late,'other_rejections':checks,'reordered_succeeded_without_admission':True},'gpu_seconds':0,'remote_jobs':0,'external_admission':False}
        return metadata

if __name__=='__main__':
    if sys.argv[1:2]==['--cells']:cells(*sys.argv[2:])
    else:
        p=argparse.ArgumentParser();p.add_argument('--ml-python',default=sys.executable);p.add_argument('--kernel-python');p.add_argument('--output',type=Path)
        a=p.parse_args();b=enc(test(a))
        if a.output:a.output.write_bytes(b)
        else:sys.stdout.buffer.write(b)
