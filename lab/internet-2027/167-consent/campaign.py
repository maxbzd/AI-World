"""Drive the actual R6 HTTP and SQLite paths on disposable fictional saves, not a model of the API."""
import argparse, collections, contextlib, hashlib, json, os, pathlib, secrets, shutil, sqlite3, subprocess, tempfile, time
import urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

SURFACES = ('link','collection','archive','export','cache','history','reuse')
def cli(binary,*args):
    subprocess.run([str(binary),*map(str,args)],stdout=subprocess.DEVNULL,check=True)
def journal(p):
    with sqlite3.connect(p) as c:
        return [(t,k,s,json.loads(v)) for t,k,s,v in c.execute('select t,kind,subject,payload from events order by seq')]
def ordinary(rows):return [r for r in rows if r[1]!='consent167']
def canonical_protected(rows):
    # Different files deliberately mint distinct edit stamps. Preserve their
    # relationships, all commands, bodies, authors, ticks and versions.
    seen={};out=[]
    for t,k,subject,payload in rows:
        if k!='consent167':continue
        r=json.loads(json.dumps(payload['record']));stamp=r.pop('stamp');r.pop('checksum')
        assert stamp not in seen;seen[stamp]=len(seen)+1;r['edition']=seen[stamp]
        c=r['command'];c['world']='<this synthetic save>'
        if c['request_id'] in ('raceA','raceB'):c['request_id']='<single winning request>'
        if 'stamp' in c['change']:c['change']['stamp']=seen[c['change']['stamp']]
        out.append([t,k,subject,r])
    return out
def raw(p):
    return json.dumps(journal(p),ensure_ascii=False,separators=(',',':')).encode()
def snapshot(p,q):
    with sqlite3.connect(p) as a,sqlite3.connect(q) as b:a.backup(b)
class Client:
    def __init__(self,base,token):self.base,self.token,self.session=base,token,None
    def req(self,path,auth=False,body=None,expect=200):
        h={'Authorization':'Bearer '+self.token} if auth else {}
        if auth and path=='/api/consent167/write':
            if self.session is None:self.state(True)
            h['X-AIWorld-Consent-Session']=self.session or ''
        if body is not None: h['Content-Type']='application/json';body=json.dumps(body).encode()
        q=urllib.request.Request(self.base+path,data=body,headers=h)
        try:response=urllib.request.urlopen(q,timeout=60)
        except urllib.error.HTTPError as e:response=e
        with response:
            data=response.read()
            assert response.status==expect,(path,response.status,expect,data[:250])
            if path.startswith('/api/consent167') or path=='/consent':assert 'no-store' in response.headers.get('Cache-Control',''),path
            return json.loads(data) if 'json' in response.headers.get('Content-Type','') else data.decode()
    def state(self,auth=False):
        r=self.req('/api/consent167/state',auth)
        if auth and r['owner']:self.session=r['owner']['session']
        return r
    def write(self,body,status=200,auth=True):return self.req('/api/consent167/write',auth,body,status)
    def read(self,link,s,auth=False,status=200):return self.req('/api/consent167/open?'+urllib.parse.urlencode({**link,'surface':s}),auth,expect=status)
@contextlib.contextmanager
def host(exe,db,actor=1,enabled=True,static='__no_files__'):
    token=secrets.token_hex(24);env={**os.environ,'AIWORLD_CONSENT':'1' if enabled else '0','AIWORLD_CONSENT_TOKEN':token,'AIWORLD_CONSENT_ACTOR':str(actor),'AIWORLD_MIND':'mock'}
    p=subprocess.Popen([str(exe),'--db',str(db),'--port','0','--static',str(static)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        url=p.stdout.readline().strip().split('http://')[-1].rstrip('/')
        assert ':' in url,(url,p.stderr.readline())
        c=Client('http://'+url,token)
        for i in range(300):
            try:c.req('/api/world');break
            except (OSError,urllib.error.URLError):
                if p.poll() is not None:raise RuntimeError(p.stderr.read())
                time.sleep(.05)
        else:raise RuntimeError('server readiness timeout')
        yield c
    finally:
        p.terminate()
        try:p.wait(timeout=6)
        except subprocess.TimeoutExpired:p.kill();p.wait()
        p.stdout.close();p.stderr.close()
def counts(rows):
    actions=[a for _,k,_,e in rows if k=='action_resolved' for a in e['actions']]
    return {'events':len(rows),'resolved':sum(k=='action_resolved' for _,k,*_ in rows),'successful':sum(bool(a.get('ok')) for a in actions),'meet':sum(a.get('ok') and a['primitive']['kind']=='meet' for a in actions)}
def run_case(exe,db,seed,extra=False):
    text='Письмо о вымышленном саде №'+str(seed)
    def policy(a='public',reuse=True,end=None):return dict(audience=a,reuse=reuse,expires=end)
    with host(exe,db) as c:
        owner=c.state(True);scope=owner['world'];assert owner['owner']['id']==1 and c.state()['owner'] is None
        assert c.state()['links']==[]
        def cmd(rev,change,key):return dict(world=scope,expected=rev,change=change,request_id=key)
        first=cmd(0,dict(op='publish',text=text,policy=policy()),'first')
        c.write(first,404,False)
        c.write({**first,'world':'not-this-world'},404)
        r=c.write(first);l1=r['link'];assert r['revision']==1 and not r['repeated']
        for s in SURFACES:assert c.read(l1,s)['text']==text
        old_export=c.read(l1,'export')['text'] # legitimate downloaded copy is NOT recalled
        current=c.read(l1,'link')['link'];assert current==l1
        copied={s:c.read(l1,s)['text'] for s in SURFACES}
        assert c.write(first)['repeated']
        if extra:
            othercmd={**first,'change':dict(op='publish',text='other',policy=policy())}
            c.write(othercmd,409)
        assert c.state(True)['owner']['preview']['currently_visible']==1
        # Different keys competing to change precisely the same version: one winner.
        edit=dict(op='set_policy',id=l1['id'],version=1,stamp=l1['stamp'],policy=policy({'readers':[2]},False))
        race=[cmd(1,edit,'raceA'),cmd(1,edit,'raceB')]
        # Same semantic change; scheduling is not used as determinism evidence.
        def racecall(v):
            try:return (200,c.write(v))
            except AssertionError as e:
                if e.args[0][1]==409:return (409,None)
                raise
        with ThreadPoolExecutor(max_workers=2) as pool:rr=list(pool.map(racecall,race))
        assert sorted(s for s,_ in rr)==[200,409]
        l2=next(v for s,v in rr if s==200)['link']
        for s in SURFACES:
            assert c.read(l1,s,status=404)==c.read({**l1,'id':9999},s,status=404)
            c.read(l2,s,status=404)
        assert old_export==text
        copy_after_revoke=sum(v==text for v in copied.values());assert copy_after_revoke==len(SURFACES)
        assert c.write(first)['repeated'] and c.state(True)['owner']['preview']['revision']==2
        assert text not in json.dumps(c.req('/api/world'),ensure_ascii=False)
        feed=c.req('/api/events?limit=5000');assert text not in json.dumps(feed,ensure_ascii=False)
        assert len([e for e in feed['events'] if e['kind']=='unavailable'])==2
        c.write(cmd(2,dict(op='withdraw',id=1,version=1,stamp=l1['stamp']),'stale-version'),409)
    with host(exe,db,actor=2) as reader:
        for s in SURFACES:
            if s in ('reuse','export'):reader.read(l2,s,True,404)
            else:assert reader.read(l2,s,True)['text']==text
        reader.write(cmd(2,dict(op='withdraw',id=1,version=2,stamp=l2['stamp']),'not-owner'),409)
    with host(exe,db) as c:
        assert c.state(True)['world']==scope
        ttl=c.state(True)['now']+1440
        l3=c.write(cmd(2,dict(op='set_policy',id=1,version=2,stamp=l2['stamp'],policy=policy(end=ttl)),'set-ttl'))['link']
        assert c.read(l3,'link')['text']==text
        # ID-only fallback selects the latest edition after a regrant, not the version originally pinned.
        by_id=next(x for x in c.state()['links'] if x['id']==l1['id'])
        id_only_after_regrant=sum(c.read(by_id,s)['text']==text for s in SURFACES)
        for surface in SURFACES:c.read(l1,surface,status=404)
        c.req('/api/run',body={'days':1})
        assert c.state(True)['now']==ttl
        for s in SURFACES:c.read(l3,s,True,404)
        l4=c.write(cmd(3,dict(op='publish',text='Другой вымышленный текст',policy=policy()),'another'))['link']
        preview=c.state(True)['owner']['preview'];assert preview['publications']==2 and preview['currently_visible']==1
        c.write(cmd(4,dict(op='close',preview_revision=3,publication_count=2),'stale-close'),409)
        c.write(cmd(4,dict(op='close',preview_revision=4,publication_count=2),'close'))
        for s in SURFACES:c.read(l4,s,True,404)
        assert c.state(True)['owner']['preview']['closed']
    with host(exe,db) as c:
        assert c.state(True)['owner']['preview']['closed']
        for link in [l1,l2,l3,l4]:
            for s in SURFACES:c.read(link,s,True,404)
    rows=journal(db);assert sum(k=='consent167' for _,k,_,_ in rows)==5
    assert text.encode() in raw(db)
    return dict(routes=len(SURFACES),static_copy_stale=copy_after_revoke,id_only_wrong_version=id_only_after_regrant,strict_wrong_version=0,protected_events=5,origin_still_in_replay=True,expired_at=ttl,race_winners=1,links=[l1,l2,l3,l4])
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--stock',required=True,type=pathlib.Path);ap.add_argument('--engine',required=True,type=pathlib.Path);ap.add_argument('--server',required=True,type=pathlib.Path);ap.add_argument('--seeds',nargs='+',type=int,required=True);args=ap.parse_args()
    stock,engine,server=[p.resolve() for p in (args.stock,args.engine,args.server)]
    for seed in args.seeds:
        with tempfile.TemporaryDirectory(prefix=f'r6-consent-{seed}-') as td:
            d=pathlib.Path(td);base=d/'base.db';aa=d/'aa.db';off=d/'off.db';on=d/'on.db';repeat=d/'repeat.db'
            for cmd,p in [(stock,base),(stock,aa),(engine,off)]:
                cli(cmd,'new','--db',p,'--seed',seed,'--residents',16);cli(cmd,'run','--db',p,'--days',7,'--mind','mock')
            assert raw(base)==raw(aa)==raw(off)
            before=journal(base);snapshot(base,on);snapshot(base,repeat)
            baseline_bytes=base.stat().st_size
            with host(server,off,enabled=False) as c:c.req('/api/consent167/state',expect=404)
            cli(stock,'run','--db',base,'--days',1,'--mind','mock')
            t=time.monotonic();a=run_case(server,on,seed,True);elapsed=time.monotonic()-t;b=run_case(server,repeat,seed)
            assert ordinary(journal(on))==ordinary(journal(repeat))==journal(base)
            assert canonical_protected(journal(on))==canonical_protected(journal(repeat))
            assert a['links'][0]['world']!=b['links'][0]['world']
            with host(server,on) as c:c.read(b['links'][-1],'history',True,404)
            print(json.dumps(dict(seed=seed,base=counts(before),day8=counts(journal(base)),off_equal=True,repeat_native_equal=True,repeat_protected_canonical_equal=True,old_export_recall=False,admitted_extra_bytes=on.stat().st_size-base.stat().st_size,bytes_before=baseline_bytes,seconds=round(elapsed,3),**{k:v for k,v in a.items() if k!='links'})),flush=True)
if __name__=='__main__':main()
