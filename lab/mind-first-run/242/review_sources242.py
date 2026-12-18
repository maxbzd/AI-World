"""Reproduce reviewer findings with the exact pinned upstream sources, after verifying their hashes. No provider calls."""
import hashlib,importlib,json,socket,sqlite3,sys,tempfile
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parent
def main(root):
    m=json.loads((D/'manifest.json').read_bytes())
    for key,lock in m['sources'].items():
        b=(root/key).read_bytes()
        if len(b)!=lock['bytes'] or hashlib.sha256(b).hexdigest()!=lock['sha256']:raise ValueError('source pin: '+key)
    sys.path[:0]=[str(root/'lab/mind-first-run'/str(n)) for n in (235,236)]
    from kagglesdk.kernels.types.kernels_api_service import ApiSaveKernelResponse
    from transport235 import Journal,Stop,Transport
    ref='synthetic/a'; raw=dict(ref=ref,kernelId=1,versionNumber=1)
    with tempfile.TemporaryDirectory() as t,patch.object(socket.socket,'connect',side_effect=AssertionError('no sockets')) as net:
        p=Path(t)/'ledger';journal=Journal(p);fields=(ref,'a'*64,'b'*64,'c'*64,'d'*64,'e'*40);journal.reserve(*fields)
        try:Transport.saved_version(json.dumps(dict(raw,code=7,message='failure')).encode(),ref)
        except Stop as exc:assert 'reconcile only' in str(exc)
        else:raise AssertionError('contradictory save accepted')
        for defaults in (True,False):
            parsed=Transport.saved_version(ApiSaveKernelResponse.from_dict(raw).to_json(ignore_defaults=defaults).encode(),ref)
            assert parsed=={'ref':ref,'version':1,'kernel_id':1,'session_id':None}
        try:journal.reserve(*fields)
        except Stop as exc:assert 'reconcile only' in str(exc)
        else:raise AssertionError('duplicate reserve')
        with sqlite3.connect(p) as db:assert db.execute('SELECT phase FROM intents').fetchall()==[('RESERVED_NO_SEND',)]
        assert not net.called
    print('235: contradiction rejected; 2 official SDK representations; 1 intent, 0 submissions, 0 sockets')
    import gate242 as g
    import run236 as runner
    import export211
    from test_transport235 import Cases,REF,STATE,RECEIPT
    H=g.sha;C=g.A['code'];ids=[c['id'] for c in C['cases']]
    profile=runner.billing(False)
    assert profile['provider_charge'] is profile['provider_gpu_seconds'] is profile['observed_local_external_charge'] is None
    assert profile['allowed_job_budget']=={'currency':'USD','minor':0}
    rows=[]
    for lock in C['cases'][:2]:
        rows.append(dict(case_id=lock['id'],raw_text='synthetic-only '+lock['id'],token_ids=[7,151645],
             stop_reason='eos',latency_ms=1.0,input_sha256=lock['input_sha256'],prompt_sha256=lock['prompt_sha256']))
    # Third started; second raw durable before classification; first classified without billing.
    u=runner.unpriced_attempt(rows[0]);assert 'cost' not in u
    state=dict(schema=1,status='partial',reason='interrupted',model=C['model'],revision=C['revision'],
        runner_sha256=C['runner_sha256'],public_sha256=C['inputs_sha256'],weights_verified=True,
        case_ids=ids,started=ids[:3],primary=rows,unpriced_attempts=[u],attempts=[],billing=profile,resources={})
    b=g.canon(state);receipt=dict(schema=1,state_sha256=H(b),state_bytes=len(b),runner_sha256=C['runner_sha256'],status='partial')
    fake={STATE:b,RECEIPT:g.canon(receipt)};hm={k:H(v) for k,v in fake.items()}
    source=dict(ref='synthetic/review',version=8,session=86,intent='simulated-244-one')
    c=g.counts('offline-synthetic',source,fake,{**source,'hashes':hm})
    assert [c[k] for k in ('planned','started','raw_records','unpriced_classifications','strict_priced_rows','started_without_primary','unstarted')]==[12,3,2,1,0,1,9]
    tapped=Cases('test_results_real_wire_and_jsonl');tapped.setUp()
    try:
        tapped.rpc['GetKernel']['blob']['source']=(root/'lab/mind-first-run/236/run236.py').read_text()
        tapped.files=fake
        values,primary_jsonl,resources=tapped.c.results(REF,1,C['runner_sha256'],hm,make_session=tapped.dl)
        assert values==fake and [json.loads(l) for l in primary_jsonl.splitlines()]==rows
    finally:tapped.doCleanups()
    with tempfile.TemporaryDirectory() as t:
        p=Path(t);(p/'state.json').write_bytes(b);(p/'receipt.json').write_bytes(fake[RECEIPT])
        stmt=dict(schema=export211.GATE,provider_execution_id='synthetic/only-86',state_sha256=H(b),source_evidence_sha256='d'*64,charge_by_attempt={u['attempt_id']:{'currency':'USD','minor':3}});f=p/'fake-billing.json';f.write_bytes(g.canon(stmt))
        for sh in [None,'f'*64,H(b)]:
            try:export211.export(p,f,H(b),sh)
            except ValueError:pass
            else:raise AssertionError('unbound billing accepted')
        paid=json.loads(export211.export(p,f,H(b),H(f.read_bytes())))
        assert paid['cost']=={'currency':'USD','minor':3} and paid['raw_output']==rows[0]['raw_text']
        stmt['state_sha256']='0'*64;f.write_bytes(g.canon(stmt))
        try:export211.export(p,f,H(b),H(f.read_bytes()))
        except ValueError as exc:assert 'billing_result_binding' in str(exc)
        else:raise AssertionError('foreign state billed')
    print('236: unknown external charge preserved. 12 planned/3 started/2 raw/1 unpriced/0 priced; 235 returns both original rows offline. 4 unbound billing controls rejected; one synthetic 3-cent attribution preserved, actual cost unobserved.')

if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions must be on')
    main(Path(sys.argv[1]))
