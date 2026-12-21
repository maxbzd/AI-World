from test import D,T,WD,backup
import os,socket,subprocess,time,urllib.request,urllib.error,json,sys,tempfile,zipfile,hashlib,pathlib
from contextlib import closing
def rq(url,body=None):
 b=json.dumps(body).encode() if body is not None else None
 r=urllib.request.Request(base+url,data=b,headers={'Content-Type':'application/json','X-AIWorld':'local'})
 return json.loads(urllib.request.urlopen(r,timeout=15).read())
with closing(socket.socket()) as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
base='http://127.0.0.1:'+str(port)
with tempfile.TemporaryDirectory(dir=D,prefix='r6-') as td:
 profile=pathlib.Path(td);bin=T/'AIWorld'
 a=subprocess.Popen([str(bin),'--no-browser','--session-settings','--data',td,'--port',str(port)],cwd=WD,env={**os.environ,'AIWORLD_HOME':str(WD),'AIWORLD_NO_BROWSER':'1'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:
  for _ in range(120):
   try:rq('/app/api/worlds');break
   except OSError:time.sleep(.1)
  rq('/app/api/settings',{'mode':'mock','check_updates':False});wid=rq('/app/api/worlds',{'name':'QA private 132663','seed':132663,'residents':24,'open':False})['id'];db=profile/'worlds'/wid/'world.db';backup(D/'qa132663.db',db);v='/app/api/worlds/'+wid+'/vacancies'
  scope=rq(v,{'type':'status'})['scope'];old='independent private scenic drawing 132663';new='NEW independent draft not submitted';who=json.loads((D/'meta.json').read_text())
  def view(i):return rq(v,{'type':'view','actor':i,'site':'indeed','scope':scope})
  assert view(who['actor'])['resume'][0]==new
  assert old not in str(view(who['owners'][1])) and new not in str(view(who['outsider']))
  for flags,raw in (({},False),):
   info=rq('/app/api/export',{'world':wid,**flags})
   with zipfile.ZipFile(info['path']) as z:
    assert ('world/world.db' in z.namelist())==raw
    if not raw:assert all(old.encode() not in z.read(k) and new.encode() not in z.read(k) for k in z.namelist())
  rq('/app/api/worlds/'+wid+'/open',{})
  public=rq('/api/events?after=0&limit=100');ev=public['events'];masked=[x for x in ev if x['kind']=='private_record'];assert len(masked)>=10 and all(x['subject'] is None and x['payload']=={'type':'private_record'} for x in masked);assert old not in str(ev) and new not in str(ev)
  print(json.dumps({'binary_sha256':hashlib.sha256(bin.read_bytes()).hexdigest(),'HTTP_status':True,'default_export_no_DB_or_markers':True,'explicit_export':'not tested','public_private_rows':len(masked),'resident_view_enforced':True},indent=2))
 finally:a.terminate();a.wait(timeout=15)
