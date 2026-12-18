"""Real local R6 WebSocket plus REST cursor; only newly generated fictional data."""
import argparse
import json
import pathlib
import tempfile
from websockets.sync.client import connect
from campaign import cli, host

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('stock','server'): p.add_argument('--'+k,type=pathlib.Path,required=True)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='r6-167-stream-') as td:
        db=pathlib.Path(td)/'local.db'
        cli(a.stock.resolve(),'new','--db',db,'--residents',16,'--seed',167151)
        with host(a.server.resolve(),db) as c, connect(c.base.replace('http://','ws://')+'/ws',proxy=None,open_timeout=8) as ws:
            hello=json.loads(ws.recv(timeout=8));assert hello['type']=='hello'
            after=hello['last_seq'];owner=c.state(True);marker='PRIVATE FICTIONAL GARDEN 167151'
            receipt=c.write(dict(world=owner['world'],expected=0,request_id='private',change=dict(op='publish',text=marker,policy=dict(audience='private',expires=None,reuse=False))))
            assert c.read(receipt['link'],'link',True)['text']==marker
            c.read(receipt['link'],'link',False,404)
            feed=c.req('/api/events?after='+str(after))
            assert feed['events']==[dict(seq=after+1,kind='unavailable',subject=None,payload={})]
            ws.send(json.dumps(dict(type='run',days=1)))
            frames=0;events=0
            while frames<100:
                msg=json.loads(ws.recv(timeout=30));frames+=1
                assert marker not in json.dumps(msg)
                assert 'consent167' not in [r.get('kind') for r in msg.get('events',[])]
                assert msg['type']!='error',msg
                events+=len(msg.get('events',[]))
                if msg['type']=='run_finished':break
            assert frames<100 and events>0,(frames,events)
            final=c.req('/api/events?after='+str(after))
            assert final['events'][0]==feed['events'][0] and marker not in json.dumps(final)
            print(json.dumps(dict(seed=167151,day1_stream_frames=frames,stream_ordinary_events=events,rest_protected_neutral_rows=1,owner_read=True,observer_denied=True,protected_text_in_stream=False)))
if __name__=='__main__':main()
