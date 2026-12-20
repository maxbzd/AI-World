"""Check the shipped public event endpoint against a copied synthetic owner save.
Only starts the provided local binary, uses an OS-selected loopback port and GET, then stops it.
"""
import json,pathlib,re,sqlite3,subprocess,sys,tempfile,urllib.request
def run(server,db_path):
    with tempfile.TemporaryDirectory(prefix="culture175-public-") as td:
        copy=str(pathlib.Path(td)/"world.sqlite")
        original=sqlite3.connect(pathlib.Path(db_path).resolve().as_uri()+"?mode=ro",uri=True)
        with sqlite3.connect(copy) as dup:original.backup(dup)
        expected={}
        for seq,raw in original.execute("select seq,payload from events where kind='action_resolved'"):
            acts=json.loads(raw)['actions']
            if any(a.get('culture') for a in acts):expected[seq]=[a['primitive'] for a in acts]
        assert expected,"no marked synthetic actions to check"
        child=subprocess.Popen([server,'--db',copy,'--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            first=child.stdout.readline();m=re.search(r'http://127\.0\.0\.1:(\d+)',first)
            if not m:raise RuntimeError("server failed to open own listener: "+first)
            base='http://127.0.0.1:'+m.group(1);after=0;matched=set();seen=0
            # No proxy/connectors/service calls; only this process's random loopback port.
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            while True:
                with opener.open(base+'/api/events?after='+str(after)+'&limit=128',timeout=10) as rx: page=json.load(rx)
                for row in page['events']:
                    acts=row['payload'].get('actions',[])
                    assert not any('culture' in a for a in acts)
                    n=row['seq']
                    if n in expected:
                        assert [a['primitive'] for a in acts]==expected[n];matched.add(n)
                    seen+=1
                if page['last_seq']==page['head_seq']:break
                assert page['last_seq']>after;after=page['last_seq']
            assert matched==set(expected)
            print(json.dumps({'synthetic_rows':seen,'owner_marked':len(expected),'visible_primitives_preserved':len(matched),'public_culture_fields':0}))
        finally:
            child.terminate()
            try:child.wait(5)
            except subprocess.TimeoutExpired:child.kill();child.wait()
if __name__=='__main__':run(str(pathlib.Path(sys.argv[1]).resolve()),sys.argv[2])
