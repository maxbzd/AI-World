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
if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions must be on')
    main(Path(sys.argv[1]))
