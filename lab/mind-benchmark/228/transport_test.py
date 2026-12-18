"""Loopback deadline control. No real key, quota, model or network outside localhost."""
import json,sys,tempfile,threading,secrets,socket,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
def run(hostdir):
    sys.path.insert(0,str(hostdir));import serve
    with tempfile.TemporaryDirectory() as root:
        class One:
            def take(self):
                if not hasattr(self,'db'):self.db=serve.Ticket(Path(root)/'ledger',2)
                return self.db.take()
        calls=[];token=secrets.token_hex(24)
        def fn(msg,limit):calls.append(1);return json.dumps(serve.FIXTURE)
        s=serve.State('mind205-mock',token,One(),lambda:fn,'timeout')
        with serve.setup(0,s) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                payload=dict(model='mind205-mock',messages=[dict(role='system',content='Synthetic fixture'),dict(role='user',content='Synthetic turn')],max_tokens=8,temperature=0)
                req=Request(f'http://127.0.0.1:{server.server_port}/v1/chat/completions',json.dumps(payload).encode(),{'Authorization':'Bearer '+token})
                try:
                    with urlopen(req,timeout=.15):raise ValueError('deadline lost')
                except (TimeoutError,socket.timeout):pass
                # Same session: an explicit retry cannot consume a second inference.
                try:
                    with urlopen(req,timeout=5):raise ValueError('duplicate accepted')
                except HTTPError as e:
                    if e.code!=409:raise
                if len(s.meta)!=len(calls) or len(calls)!=1:raise ValueError('lost or repeated inference')
                print('timeout control: caller timed out, explicit retry HTTP 409, one fixture inference',flush=True)
            finally:server.shutdown();thread.join(4)
if __name__=='__main__':run(Path(sys.argv[1]))
