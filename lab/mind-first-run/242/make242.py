"""Build the negative admission record from independent pinned source bytes, no imports from audited code."""
import ast, hashlib, json
from pathlib import Path
from datetime import datetime
ROOT = Path(__file__).resolve().parent
PINS = {"202":"3ea7ee13f0ee1651f95268ff6c7475030a2e990a","208":"0d68d876ae702ad0e0276fa5a38aca76d3457fb1","209":"90e62743041c8d3593af5984a1c852957359f6ee","210":"c1d89adb51c2d58f88a1a9862fe6cfc0aeb5ffe3","211":"213b0c311d43d9e4e118c4194d90b493cf4de68e","229":"9ca4776b76f2f41cd28992ceac298d2a04aca07b","233":"0548a024b6d1d05d8602cdc8c471fd1007ebc234","234":"0ef6de0613cd7eaae858d6bc3db954500307cfec","235":"f679768bdafa25647ccbf1610b10144d36ec92fb","236":"4840ee6be0faa34f67b94b170c31c7c0e3aba914"}
BASE = '0c489d9a5208e2b533baa528bb492a052d0966ab'
RUNNER = '8f8a3ee59553d11a4ed7c96930e70003682df2677deb5d4a87aed163821175fd'
MODEL = 'Qwen/Qwen3-4B-Instruct-2507'
REV = 'cdbee75f17c01a7cc42f958dc650907174af0554'
def dump(x):
    return (json.dumps(x,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def make(lab):
    p=lab/'mind-first-run/236'
    src=(p/'run236.py').read_bytes()
    def read(f):return json.loads(f.read_bytes())
    job=read(p/'job244.json')
    if sha(src)!=RUNNER or job['package_sha256']!=RUNNER or job['submit_enabled'] is not False:
        raise ValueError('runner pin')
    globals_={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id in {'PUBLIC','FILES','PROMPT_LOCKS','MODEL','REV','PKG'}}
    public=(lab/'mind-benchmark/209/evidence/public.jsonl').read_bytes()
    if public!=globals_['PUBLIC'].encode() or sha(public)!=job['inputs_sha256']:raise ValueError('inputs')
    inputs=[json.loads(l) for l in public.splitlines()]
    trace=[x for l in (lab/'mind-benchmark/209/evidence/tokenization.jsonl').read_bytes().splitlines() if (x:=json.loads(l))['method_id']==MODEL+'@free']
    cases=[]
    for x,t in zip(inputs,trace,strict=True):
        visible={k:x[k] for k in ('observation','allowed_tools')}
        h=sha(json.dumps(visible,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
        if x['case_id']!=t['case_id'] or h!=t['input_sha256'] or globals_['PROMPT_LOCKS'][x['case_id']]!=[t['prompt_sha256'],t['token_ids_sha256']]:raise ValueError('case pin')
        cases.append(dict(id=x['case_id'],language=x['language'],input_sha256=h,prompt_sha256=t['prompt_sha256'],token_ids_sha256=t['token_ids_sha256']))
    if [r['id'] for r in cases]!=['open209-%02d'%i for i in range(12)]:raise ValueError('12 cases')
    pilot=read(lab/'mind-free/202/models.json')['baseline']
    reg=read(lab/'mind-benchmark/208/registry.json')['profiles'][0]
    if not (pilot['repo']==reg['repo']==globals_['MODEL']==MODEL and pilot['revision']==reg['revision']==globals_['REV']==REV):raise ValueError('origin')
    files=globals_['FILES'];by={x['path']:x for x in reg['files']}
    if len(files)!=10 or set(files)!=set(pilot['files']):raise ValueError('file list')
    for name,(size,digest) in files.items():
        f=by[name]
        if pilot['files'][name]!={'size':f['size'],'digest':f['digest']} or [size,digest]!=[f['size'],f.get('observed_sha256',f['digest'])]:raise ValueError(name)
    for n in ['public','attempts']:
        if (p/'audit-schema'/(n+'.json')).read_bytes()!=(lab/'mind-benchmark/211/schemas'/(n+'.json')).read_bytes():raise ValueError('schema')
    facts=['current_account_and_unused_intent','zero_price_no_auto_renew','remaining_gpu_quota','private_isolated_destination','device_count_and_effective_server_timeout','version_to_compute_session_and_cancellation','unmodified_approved_transport','official_pinned_kaggle_asset','runtime_image','independent_download_digests','approved_full_wire_digest']
    return dict(schema='aiworld-242/v1',brief=BASE,pins=PINS,verdict='NO_SUBMIT',external_admitted=False,
                validity={'review_as_of_utc':'2026-12-18T11:00:00Z','review_expires_utc':'2026-12-19T11:00:00Z','meaning':'offline snapshot; a denial never becomes permission after expiry; every changed SHA invalidates it'},
                code=dict(runner_sha256=RUNNER,bytes=len(src),filename='run236.py',profile='full pinned safetensors; torch.float16 inference (not BF16 or Q4)',model=MODEL,revision=REV,inputs_sha256=sha(public),cases=cases,synthetic_dev_only=True,
                          weights_verified_by_auditor=False,model_files=files,versions=globals_['PKG'],result_max_bytes={k:v['max_bytes'] for k,v in job['result_files'].items()}),
                budget=dict(sessions=1,primary_generations=12,automatic_retries=0,seconds=1800,provider_devices_ceiling=2,aggregate_gpu_seconds_ceiling=3600,profile_devices=1,profile_gpu_seconds_ceiling=1800,internal_watchdog_seconds=1620,usd=0,allow_paid_fallback=False),
                facts={k:None for k in facts},owner=dict(provenance='Separate direct owner instruction in first-run dispatch, 2026-12-18; not a repository-supplied grant.',operator=244,scope='one private free run only after an independent positive review',consumption_verified=None,reviewer_is_not_owner=True),
                transport='read + serialization only; no installed one-shot submit channel confirmed; no provider session verified',
                outcome=dict(submissions=0,model_generations_by_242=0,gpu_seconds_by_242=0,spend_usd_by_242=0,observed_future_charge=None),
                blocking=['no positive independent admission','unattested facts; no verified cancel binding','two corrected code defects independently re-tested; no live operator or provider obligations established'])
if __name__=='__main__':
    import argparse,sys
    a=argparse.ArgumentParser();a.add_argument('lab',type=Path);opts=a.parse_args()
    sys.stdout.buffer.write(dump(make(opts.lab)))
