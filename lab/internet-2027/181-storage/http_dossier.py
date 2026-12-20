"""Real R6 HTTP dossier: without/with the owner-only display flag on one synthetic database."""
import argparse, json, os, sqlite3, subprocess, tempfile, urllib.request, time
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument('--engine',type=Path,required=True);p.add_argument('--server',type=Path,required=True)
    p.add_argument('--pack',default='data/world/kyiv-2019');a=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/'world.db'
        subprocess.run([a.engine,'new','--seed','181090','--residents','16','--db',db,'--pack',a.pack],check=True,stdout=subprocess.DEVNULL)
        with sqlite3.connect(db) as c:
            for i in range(605):
                dst=1 if i==0 else 2
                c.execute("INSERT INTO events(t,kind,subject,payload) VALUES(0,'god',NULL,?)",
                          (json.dumps({'type':'god','targets':[dst],'ops':[],'note':'history-181-target' if dst==1 else 'other-resident-only'}),))
        seen=[]
        for mode in ['0','1']:
            with subprocess.Popen([a.server,'--db',db,'--pack',a.pack,'--port','0','--static',tmp],
                            env={**os.environ,'AIWORLD_STORAGE181':mode,'AIWORLD_MIND':'mock'},
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as app:
                try:
                    url='http://'+app.stdout.readline().split('http://')[-1].strip().strip('/')+'/api/resident/1'
                    for i in range(50):
                        try:
                            with urllib.request.urlopen(url,timeout=4) as response:
                                card=json.load(response);break
                        except OSError:
                            if app.poll() is not None:raise RuntimeError(app.stderr.read())
                            time.sleep(.1)
                    else:raise RuntimeError('server unavailable')
                    timeline=json.dumps(card['timeline'],ensure_ascii=False)
                    if 'other-resident-only' in timeline:raise RuntimeError('foreign entry in timeline')
                    seen.append('history-181-target' in timeline)
                finally:
                    app.terminate()
                    try:app.wait(timeout=5)
                    except subprocess.TimeoutExpired:app.kill()
        if seen!=[False,True]:raise RuntimeError(f'wrong before/after: {seen}')
        print(json.dumps({'seed':181090,'other_events':604,'target_event_in_dossier_base':seen[0],'target_event_in_dossier_candidate':seen[1],'foreign_notes_in_timeline':0}))
if __name__=='__main__': main()
