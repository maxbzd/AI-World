"""Warm-start cost of opening owner desk and issuing one booking delivery at 500/1000/3000 residents. Not a long-run benchmark."""
import json,os,pathlib,subprocess,sys,tempfile,time
if not __debug__: raise SystemExit("assertions required")
stock,cli=map(lambda p:pathlib.Path(p).resolve(),sys.argv[1:3])
def invoke(argv,stdin=None):
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as inp:
        if stdin is not None:inp.write(json.dumps(stdin).encode())
        inp.seek(0);t=time.monotonic()
        with subprocess.Popen(list(map(str,argv)),stdin=inp,stdout=out,stderr=subprocess.DEVNULL, env={**os.environ,'AIWORLD_SERVICES':'1'}) as p:
            _,status,usage=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
        assert p.returncode==0;(ms,rss)=(round(1000*(time.monotonic()-t),2),usage.ru_maxrss);out.seek(0);return out.read(),[ms,rss]
def main():
    for n in [500,1000,3000]:
        with tempfile.TemporaryDirectory() as td:
            db=pathlib.Path(td)/'world.db';invoke([stock,'new','--db',db,'--residents',n,'--seed',153050+n])
            start=db.stat().st_size;cmd=[cli,'--db',db,'--actor',1];raw,before=invoke(cmd+['desk']);d=json.loads(raw)
            def put(actor,op):
                prefix=[cli,'--db',db,'--actor',actor];raw,_=invoke(prefix+['desk']);d=json.loads(raw)
                req=dict(actor=actor,world_id=d['world_id'],expected_revision=d['revision'],expected_minute=d['now'],request_id='scale'+str(d['revision']),op=op)
                raw,cost=invoke(prefix+['god','--confirm'],req);reply=json.loads(raw);assert reply['status']=='Applied';return reply['event'],cost
            source,_=put(1,dict(op='endpoint',label='Мастерская'));dest,_=put(2,dict(op='endpoint',label='Календарь'))
            obj,_=put(1,dict(op='object',endpoint=source,share=True,source=dict(kind='appointment',title='Встреча',minute=d['now']+1440)))
            link,_=put(1,dict(op='link',spec={'from':source,'to':dest,'input':'booking','output':'calendar'}))
            put(1,dict(op='permit',root=obj,to=dest,allow=True));put(2,dict(op='consent',link=link,version=1,accept=True))
            event,apply=put(1,dict(op='deliver',link=link,version=1,object=obj))
            raw,after=invoke([cli,'--db',db,'--actor',2,'desk']);assert json.loads(raw)['cards'][0]['id']==event
            print(json.dumps(dict(residents=n,event=event,ms_rss_kib_before=before,ms_rss_kib_delivery=apply,ms_rss_kib_after=after,file_delta=db.stat().st_size-start)),flush=True)
if __name__=='__main__':main()
