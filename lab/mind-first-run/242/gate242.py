"""Offline independent verifier. No network, provider client, send method or live positive return."""
import hashlib,json,sys,math
from datetime import datetime, timezone
from pathlib import Path
D=Path(__file__).resolve().parent
A=json.loads((D/'admission.json').read_bytes())
class Reject(ValueError):pass
def require(value,reason):
    if not value:raise Reject(reason)
def eq(a,b):return type(a) is type(b) and a==b
def sha(b):return hashlib.sha256(b).hexdigest()
def strict_json(b):
    def pairs(items):
        d=dict(items);require(len(d)==len(items),'duplicate key');return d
    def bad(v):raise Reject('nonfinite')
    return json.loads(b,object_pairs_hook=pairs,parse_constant=bad)
def canon(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def local_plan(mode,plan,clock):
    require(mode=='offline-synthetic','NO_SUBMIT')
    require(clock.tzinfo is not None,'clock')
    at=datetime.fromisoformat(A['validity']['review_as_of_utc']);end=datetime.fromisoformat(A['validity']['review_expires_utc'])
    require(at<=clock<end,'stale review')
    for field,value in {
        'script_sha256':A['code']['runner_sha256'],'runner_sha':A['pins']['236'],'transport_sha':A['pins']['235'],
        'model_rev':A['code']['revision'],'public_sha256':A['code']['inputs_sha256'],
        'private':True,'dedicated':True,'internet':False,'paid_fallback':False,'price_minor':0,
        'accelerator':'T4','devices':1,'state':'new','trial_index':1,'retry':0,'wall_seconds':1800,
        'max_primary':12,'gpu_seconds_cap':1800,'credential_in_worker':False,'service_enforced':True,
        'owner_condition':'simulated','intent_ledger':'synthetic-only'
    }.items():require(eq(plan.get(field),value),field)
    return 'LOCAL_SIMULATION_ONLY'
def simulated_outputs(mode,source,files,anchors):
    require(mode=='offline-synthetic','NO_SUBMIT')
    # Caller supplies the independently observed service tuple and digest map, never the model's own receipt.
    require(type(source) is dict and type(anchors) is dict and
            eq(source.get('ref'),anchors.get('ref')) and eq(source.get('version'),anchors.get('version'))
            and eq(source.get('session'),anchors.get('session')) and eq(source.get('intent'),anchors.get('intent'))
            and type(anchors.get('ref')) is str and anchors['ref'].startswith('synthetic/')
            and all(type(anchors.get(k)) is int and anchors[k]>0 for k in ['version','session'])
            and anchors.get('intent')=='simulated-244-one','service identity')
    caps=A['code']['result_max_bytes']
    require(type(files) is dict and set(files)==set(caps) and set(anchors.get('hashes',{}))==set(caps),'files')
    for k,limit in caps.items():
        b=files[k];require(type(b) is bytes and 0<len(b)<=limit,'size')
        require(sha(b)==anchors['hashes'][k],'independent digest')
    S,R='result236/state.json','result236/receipt.json'
    s,r=strict_json(files[S]),strict_json(files[R]);require(type(s) is dict and type(r) is dict,'object')
    expected=A['code'];ids=[x['id'] for x in expected['cases']]
    require(eq(r.get('schema'),1) and eq(r.get('state_bytes'),len(files[S])) and r.get('state_sha256')==sha(files[S]) and r.get('runner_sha256')==expected['runner_sha256'],'receipt')
    require(s.get('runner_sha256')==expected['runner_sha256'] and s.get('model')==expected['model'] and s.get('revision')==expected['revision'] and s.get('public_sha256')==expected['inputs_sha256'],'profile')
    require(r.get('status')==s.get('status')=='complete' and s.get('reason')=='complete' and s.get('weights_verified') is True,'not complete')
    require(s.get('case_ids')==s.get('started')==ids and type(s.get('primary')) is list and type(s.get('attempts')) is list and len(s['primary'])==len(s['attempts'])==12,'coverage')
    for lock,row,a in zip(expected['cases'],s['primary'],s['attempts'],strict=True):
        require(type(row) is dict and type(a) is dict and row.get('case_id')==a.get('case_id')==lock['id'] and row.get('prompt_sha256')==lock['prompt_sha256'] and row.get('input_sha256')==lock['input_sha256'],'row binding')
        raw=row.get('raw_text');tok=row.get('token_ids')
        require(type(raw) is str and raw.strip() and len(raw)<=16384 and type(tok) is list and 1<=len(tok)<=96 and all(type(x) is int and 0<=x<151936 for x in tok),'empty or invalid primary')
        require(row.get('stop_reason') in ('eos','length') and ((tok[-1] in (151643,151645)) if row['stop_reason']=='eos' else len(tok)==96),'stop reason')
        require(a.get('run_id')=='open236-v1' and a.get('attempt_id')=='open236-v1:'+lock['id'] and a.get('model_revision')==expected['revision'] and a.get('method_id')==expected['model']+'@free' and eq(a.get('repeat'),0) and eq(a.get('seed'),209) and a.get('raw_output')==raw and a.get('actor')=='real_model' and a.get('event_refs')==[],'attempt')
    return {'label':'SYNTHETIC_ONLY','rows':12,'game_events':0,'remote_runs':0,'actual_provider_cost':None}
def main():
    print(json.dumps({'verdict':A['verdict'],'launch_allowed':False,'jobs':0,'operator':244}))
    return 2
if __name__=='__main__':sys.exit(main())
