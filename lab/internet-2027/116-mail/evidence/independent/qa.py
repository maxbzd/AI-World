import json, os, sys, socket, sqlite3, subprocess as sp, tempfile,time,urllib.request as ur, zipfile,io,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[5]
bin=Path(os.environ.get('CARGO_TARGET_DIR',root/'target'))/'debug'
report={'seed':116765,'assertions':[],'http':0,'cli':0}
def check(name,actual):
 if not actual:raise AssertionError(name)
 report['assertions'].append(name)
def cli(exe,*args,data=None):
 report['cli']+=1
 p=sp.run([str(exe),*map(str,args)],input=None if data is None else json.dumps(data),capture_output=True,text=True,timeout=10);assert not p.returncode,p.stderr;return p.stdout
def post(route,v=None):
 hdr={'X-AIWorld':'1','Content-Type':'application/json'}
 with ur.urlopen(ur.Request(base+route,data=None if v is None else json.dumps(v).encode(),headers=hdr),timeout=10) as f:
  report['http']+=1;return json.load(f)
def start():
 proc=sp.Popen([str(bin/'AIWorld'),'--no-browser','--session-settings','--data',str(profile),'--port',str(port)],env={**os.environ,'AIWORLD_HOME':str(root)},cwd=root,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
 for i in range(100):
  try:post('/app/api/worlds');return proc
  except OSError:time.sleep(.1)
 raise RuntimeError('local startup')
def stop(proc):
 proc.terminate();proc.wait(timeout=10)
with tempfile.TemporaryDirectory(prefix='qa116-world-') as tmp:
 profile=Path(tmp)/'data'
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 base='http://127.0.0.1:'+str(port);proc=start()
 try:
  post('/app/api/settings',{'mode':'mock','check_updates':False})
  wid=post('/app/api/worlds',{'name':'QA mail local','seed':report['seed'],'residents':12,'open':False})['id']
  db=profile/'worlds'/wid/'world.db';rt='/app/api/worlds/'+wid+'/mail116'
  mail=lambda v:post(rt,v);sw=mail({'type':'switch','on':True});scope=sw['world_id'];sta=lambda:mail({'type':'status'})
  p=lambda i:{'kind':'person','id':i};d=lambda s:{'kind':'desk','company':116,'dept':s}
  ticket=lambda a,op:{'type':'act','request':{'actor':a,'world_id':scope,'revision':sta()['revision'],'key':'qa:'+str(sta()['revision'])+':'+str(a),'op':op}}
  act=lambda a,op:mail(ticket(a,op))['event']
  view=lambda a:mail({'type':'view','actor':a,'world_id':scope})
  msg=lambda v,i:next((m for m in v['messages'] if m['id']==i),None)
  staffing=lambda cmd:cli(bin/'examples/mail116_staff_fixture',db,cmd)
  staffing('setup')
  for who,ds in [(2,'office'),(3,'office'),(2,'orders'),(3,'people')]:act(1,{'kind':'delegate','company':116,'dept':ds,'person':who,'allow':True})
  text='LOCAL-QA116765-ATTACHMENT';body='LOCAL-QA116765-LETTER';subject='LOCAL-QA116765-ISSUE'
  doc=act(5,{'kind':'document','name':'invented file','text':text})
  act(5,{'kind':'share','document':doc,'with':d('office'),'allow':True})
  req=ticket(5,{'kind':'send','letter':{'from':p(5),'to':d('office'),'subject':subject,'text':body,'attachments':[doc],'invitation':True}})
  first=mail(req);same=mail(req);sid=first['event']
  check('identical-request-one-receipt',first['status']=='committed' and same['status']=='replayed' and same['event']==sid==sta()['revision'])
  check('distinct-recipients-same-unread',all(view(a)['unread']==1 and msg(view(a),sid)['attachments'][0]['text']==text for a in [1,2,3]))
  check('wrong-recipient-has-no-letter',not view(7)['messages'] and text not in json.dumps(view(7)))
  r3=act(3,{'kind':'reply','from':d('people'),'source':sid,'text':'QA HR response'});r2=act(2,{'kind':'reply','from':d('orders'),'source':sid,'text':'QA orders response'})
  rv=view(5)
  check('two-departments-one-thread-distinct-answers',msg(rv,r2)['thread']==sid==msg(rv,r3)['thread'] and msg(rv,r2)['from']==d('orders') and msg(rv,r3)['from']==d('people'))
  check('cross-department-answer-not-shown',msg(view(2),r3) is None and msg(view(3),r2) is None)
  check('message-does-not-create-acceptance',msg(view(2),sid)['answer'] is None)
  act(2,{'kind':'read','message':sid});check('read-does-not-mark-other-reader',not msg(view(2),sid)['unread'] and msg(view(3),sid)['unread'])
  fw=act(3,{'kind':'forward','from':p(3),'to':p(7),'source':sid,'text':'Synthetic reference'})
  check('forward-not-an-acl-grant',msg(view(7),fw)['forward']=={'state':'closed'} and text not in json.dumps(view(7)))
  staffing('leave')
  check('quit-removes-box-and-office-reply',msg(view(2),sid) is None and msg(view(2),r2) is None and d('office') not in view(2)['boxes'])
  act(5,{'kind':'share','document':doc,'with':d('office'),'allow':False})
  check('staff-member-loses-attachment',msg(view(3),sid)['attachments']==[{'state':'closed'}] and text not in json.dumps(view(3)))
  staffing('rehire');check('rehire-does-not-regrant-role',msg(view(2),sid) is None and text not in json.dumps(view(2)))
  act(1,{'kind':'delegate','company':116,'dept':'office','person':2,'allow':True})
  check('regrant-office-does-not-regrant-attachment',msg(view(2),sid)['attachments']==[{'state':'closed'}] and msg(view(2),r2) is None)
  check('invitation-still-unanswered',msg(view(5),sid)['answer'] is None)
  views={a:view(a) for a in (2,3,5,7)};rev=sta()['revision'];stop(proc);proc=start()
  check('native-R6-restart-preserves-revision-and-unread',sta()['revision']==rev and all(view(a)==v for a,v in views.items()))
  check('R6-restart-deduplicates-original-ticket',mail(req)['status']=='replayed' and sta()['revision']==rev)
  def archive(full):
   b={'world':wid}
   if full:b['include_db']=True
   url=post('/app/api/export',b)['url']
   with ur.urlopen(base+url,timeout=10) as r:report['http']+=1;return zipfile.ZipFile(io.BytesIO(r.read()))
  with archive(False) as z:check('default-zip-omits-sqlite-and-synthetic-private-data','world/world.db' not in z.namelist() and all(not any(u.encode() in z.read(n) for u in (body,subject,text)) for n in z.namelist()))
  restored=Path(tmp)/'restored.db'
  with archive(True) as z:restored.write_bytes(z.read('world/world.db'))
  def cli_view(a):return json.loads(cli(bin/'aiworld','mail','--db',restored,data={'type':'view','actor':a,'world_id':scope}))
  check('full-backup-selected-CLI-views-equal',all(cli_view(a)==v for a,v in views.items()))
  replay=json.loads(cli(bin/'aiworld','mail','--db',restored,data=req));check('restore-deduplicates-original-ticket',replay['status']=='replayed' and replay['event']==sid and replay['revision']==rev)
  report.update(revision=rev,receipt=sid,department_replies=[r2,r3],unread={a:v['unread'] for a,v in views.items()})
  for name in ['AIWorld','aiworld','examples/mail116_staff_fixture']:report[name]=hashlib.sha256((bin/name).read_bytes()).hexdigest()
  (Path(__file__).parent/'result.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
 finally:stop(proc)
