"""One-person game: the view must not offer an intervention the world refuses."""
import json,os,socket,subprocess,sys,tempfile,time
from pathlib import Path
from urllib.request import urlopen,Request
from urllib.error import HTTPError
stock,server,pack=sys.argv[1:]
with tempfile.TemporaryDirectory() as td:
    db=Path(td)/'one.db'
    subprocess.run([stock,'new','--pack',pack,'--residents','1','--db',str(db)],check=True,stdout=subprocess.DEVNULL)
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    url='http://127.0.0.1:'+str(port)+'/api/clubs'
    with (Path(td)/'log').open('wb') as log:
        p=subprocess.Popen([server,'--pack',pack,'--db',str(db),'--port',str(port)],env=os.environ|{'AIWORLD_MIND':'mock','AIWORLD_CLUBS':'1','AIWORLD_CLUB_HERO':'1'},stdout=log,stderr=log)
        try:
            for i in range(400):
                try:
                    with urlopen(url,timeout=3) as response:d=json.load(response)
                    break
                except OSError:time.sleep(.05)
            else:raise RuntimeError('server unreadable')
            code=200
            try:
                req=Request(url,headers={'Content-Type':'application/json'},data=json.dumps({'scope':d['scope'],'step':d['step']+1,'action':{'op':'story'}}).encode())
                with urlopen(req,timeout=5):pass
            except HTTPError as e:code=e.code
            print({'story_offered':d['story'],'reason':d.get('story_blocked'),'write_status':code})
            assert d['story'] is False and d.get('story_blocked') and code==409
        finally:p.terminate();p.wait(10)

