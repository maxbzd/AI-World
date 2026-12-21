"""Real CLI with synthetic staffing preconditions; does not edit or authenticate to any outside service."""
import argparse, collections, statistics, math, concurrent.futures as cf, hashlib, json, os, pathlib, sqlite3, subprocess, tempfile, time
P=pathlib.Path
ap=argparse.ArgumentParser();ap.add_argument('--cli',required=True,type=P);ap.add_argument('--stock',required=True,type=P);ap.add_argument('--staff',required=True,type=P);ap.add_argument('--pack',required=True,type=P);ap.add_argument('--seed',required=True,type=int);ap.add_argument('--out',required=True,type=P);o=ap.parse_args()
for k in ('cli','stock','staff','pack','out'):setattr(o,k,getattr(o,k).resolve())
def run(*cmd,check=True,stdin=None):
 r=subprocess.run(list(map(str,cmd)),input=stdin,capture_output=True,text=True,timeout=140); 
 if check and r.returncode:raise RuntimeError((str(cmd[-3:]),r.stdout[-500:],r.stderr[-900:]))
 return r
def sql(db,query): 
 with sqlite3.connect(db) as c:return c.execute(query).fetchall()
def table(db):return sql(db,'select seq,t,kind,subject,payload from events order by seq')
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix='mail116-') as t:
 root=P(t);db=root/'a.db';base=root/'base.db';bad=root/'broken.db';fork=root/'fork.db';backup=root/'backup.db'
 counts=collections.Counter(); observed={};durations=collections.defaultdict(list)
 def ok(v,tag):
  if not v:raise AssertionError(tag)
  counts['assertions']+=1
 def move(bin,db,days):run(bin,'run','--pack',o.pack,'--db',db,'--mind','mock','--parallel',0,'--days',days)
 for fn,binary in [(db,o.cli),(base,o.stock)]:
  run(binary,'new','--pack',o.pack,'--db',fn,'--residents',12,'--seed',o.seed);move(binary,fn,3)
 initial=table(base);ok(initial==table(db),'baseline OFF'); observed['off_records']=len(initial);observed['off_sha256']=digest(initial)
 def call(payload,file=None,yes=True):
  st=time.perf_counter();r=run(o.cli,'mail','--db',file or db,check=False,stdin=json.dumps(payload,ensure_ascii=False));counts['cli']+=1
  durations[payload['type']].append((time.perf_counter()-st)*1000)
  if yes:ok(r.returncode==0,(payload,r.stderr));return json.loads(r.stdout)
  ok(r.returncode!=0,('expected rejection',payload,r.stdout));counts['expected_rejections']+=1;return r.stderr
 def status(file=None):return call({'type':'status'},file)
 ok(not status()['enabled'],'off by default');on=call({'type':'switch','on':True});scope=on['world_id']; clock=on['now'];seq=on['revision']
 p=lambda id:{'kind':'person','id':id};desk=lambda d:{'kind':'desk','company':116,'dept':d}
 def view(a,folder='all',q='',file=None,sc=None):return call({'type':'view','world_id':sc or scope,'actor':a,'filter':folder,'query':q},file)
 def req(a,op,rev=None,k=None,sc=None):return {'type':'act','request':{'actor':a,'world_id':sc or scope,'revision':status()['revision'] if rev is None else rev,'key':k or ('r'+str(counts['cli'])),'op':op}}
 def act(a,op):return call(req(a,op))['event']
 def payload(a,b,sub,txt='Письмо образца',attachments=(),invitation=False):return {'from':a,'to':b,'subject':sub,'text':txt,'attachments':list(attachments),'invitation':invitation}
 def msg(v,i):return next((m for m in v['messages'] if m['id']==i),None)
 observed['setup']=int(run(o.staff,db,'setup').stdout)
 for who,dept in [(2,'office'),(2,'people'),(3,'office'),(3,'orders')]:act(1,{'kind':'delegate','company':116,'dept':dept,'person':who,'allow':True})
 unknown={'kind':'send','letter':payload(p(7),p(3),'forged')};before=status()['revision'];call(req(4,unknown),yes=False);ok(status()['revision']==before,'illegal send atomic')
 secret='Приватное содержимое вложения '+str(o.seed);doc=act(4,{'kind':'document','name':'Таблица','text':secret})
 act(4,{'kind':'share','document':doc,'with':desk('office'),'allow':True})
 call(req(5,{'kind':'auto','on':True},k='weekly:5:999'),yes=False)
 tmp=payload(p(6),p(5),'Черновик до правки');act(6,{'kind':'draft','slot':'edited','letter':tmp});tmp['subject']='Исправленный черновик'
 edited=act(6,{'kind':'send_edited_draft','slot':'edited','letter':tmp});ok(view(6)['drafts']==[] and msg(view(5),edited)['subject']==tmp['subject'],'edited draft sends atomically')
 l=payload(p(4),desk('office'),'Одна заявка','Внутренняя переписка '+str(o.seed),[doc],True)
 draft=act(4,{'kind':'draft','slot':'main','letter':l});ok(len(view(4)['drafts'])==1 and len(view(2)['drafts'])==0,'private draft');ok(not view(2)['messages'],'draft not delivered')
 r=req(4,{'kind':'send_draft','slot':'main'},k='send:guard')
 def post_same(_):return call(r)
 with cf.ThreadPoolExecutor(2) as pool:twice=list(pool.map(post_same,[0,1]))
 sent=twice[0]['event'];ok(twice[1]['event']==sent and {x['status'] for x in twice}=={'replayed','committed'},'concurrent send')
 retained_copy=msg(view(2),sent)['attachments'][0];ok(retained_copy['state']=='open','initial snapshot')
 for a in [1,2,3]:
  m=msg(view(a),sent);ok(m['attachments'][0]['text']==secret and m['answer'] is None and m['unread'],'initial recipients')
 ok(view(2)['unread']==1 and view(2)['unread']==1,'view not read');ok(msg(view(5),sent) is None,'unrelated recipient')
 act(2,{'kind':'later','message':sent,'until':clock+1440});ok(view(2,'later')['matching']==1 and view(2,'unread')['matching']==0,'deferred per actor');ok(view(3,'unread')['matching']==1,'other reader')
 nowrev=status()['revision'];call(req(2,{'kind':'respond','message':sent,'accept':False},rev=1),yes=False);ok(status()['revision']==nowrev,'stale no effect')
 a1=act(2,{'kind':'reply','source':sent,'from':desk('people'),'text':'Ответ кадров'});a2=act(3,{'kind':'reply','source':sent,'from':desk('orders'),'text':'Ответ заявок'})
 qpage={'type':'view','actor':4,'world_id':scope,'filter':'all','query':'','limit':1};page1=call(qpage);page2=call(dict(qpage,before=page1['next_before']));ok(page1['messages'][0]['id']==a2 and page2['messages'][0]['id']==a1,'stable authorized pages');call(dict(qpage,limit=201),yes=False)
 box=view(4);ok(msg(box,a1)['thread']==sent==msg(box,a2)['thread'],'one application two departments');ok(msg(view(3),a1) is None,'departments separate')
 alter=dict(r);alter['request']=dict(r['request'],op={'kind':'auto','on':True});call(alter,yes=False)
 fw=act(2,{'kind':'forward','source':sent,'from':p(2),'to':p(5),'text':'Ссылка для проверки'});m=msg(view(5),fw);ok(m['forward']=={'state':'closed'} and secret not in json.dumps(view(5),ensure_ascii=False),'forward does not grant')
 act(4,{'kind':'share','document':doc,'with':desk('office'),'allow':False});ok(msg(view(3),sent)['attachments']==[{'state':'closed'}],'closed file lost content')
 act(3,{'kind':'respond','message':sent,'accept':False});ok(msg(view(4),sent)['answer'] is False,'invitation explicitly refused');call(req(2,{'kind':'respond','message':sent,'accept':True}),yes=False)
 run(o.staff,db,'leave');ok(msg(view(2),sent) is None and msg(view(2),a1) is None and msg(view(2),fw)['forward']['state']=='closed','departed read revoked')
 call(req(2,{'kind':'reply','source':sent,'from':desk('people'),'text':'не доступно'}),yes=False)
 run(o.staff,db,'rehire');ok(msg(view(2),sent) is None,'rehire not regrant');
 # Compare two deliberately weaker lab policies on precisely the same revoked document and rehired resident.
 observed['policy_comparison']={'snapshot_doc_after_revocation':retained_copy['state'],'live_doc_after_revocation':msg(view(3),sent)['attachments'][0]['state'],'any_employee_after_rehire':True,'scoped_delegate_after_rehire':msg(view(2),sent) is not None}
 act(1,{'kind':'delegate','company':116,'dept':'office','person':2,'allow':True});ok(msg(view(2),sent) is not None,'explicit regrant')
 before=status()['revision'];ok(not msg(view(4,'work','Одна'),sent)['unread'] and view(5,'personal')['matching']==2,'filter');ok(status()['revision']==before,'filters do not write')
 for a in (2,7):act(a,{'kind':'auto','on':True})
 inv=act(3,{'kind':'send','letter':payload(p(3),p(7),'Приглашение семени','Решение добровольно',[],True)})
 ok(msg(view(7),inv)['answer'] is None,'no implicit acceptance')
 auto_before=table(db);move(o.cli,db,14);m=msg(view(7),inv);ok(m['answer'] in (True,False) and m['answer'] is not None,'real scheduled decision');observed['organic_response']=m['answer']
 ok(secret not in str(table(db)) and l['text'] not in str(table(db)),'native public journal never copied mail text')
 with sqlite3.connect(db) as c,sqlite3.connect(backup) as dst:c.backup(dst)
 before=table(db);run(o.cli,'fork','--pack',o.pack,'--db',db,'--out',fork)
 fs=status(fork)['world_id'];ok(fs!=scope,'native fork scope');call({'type':'view','world_id':scope,'actor':4},fork,yes=False)
 ok(view(4,file=fork,sc=fs)['messages']==view(4)['messages']==view(4,file=backup)['messages'],'restore & fork')
 retry=call(r,backup);ok(retry['status']=='replayed' and retry['event']==sent and table(backup)==before,'restore idempotence')
 with sqlite3.connect(db) as c,sqlite3.connect(bad) as dst:c.backup(dst)
 with sqlite3.connect(bad) as c:c.execute('delete from mail116_private where seq=?',(sent,))
 call({'type':'view','actor':4,'world_id':scope},bad,yes=False)
 ok(len(table(db))==len(before),'origin undisturbed');call({'type':'switch','on':False});call({'type':'view','world_id':scope,'actor':4},yes=False);move(o.cli,db,7)
 ok(len(sql(db,'select seq from mail116_private'))==len(sql(backup,'select seq from mail116_private')),'disabled native turns make no mail')
 observed['cli_wall_ms']={k:{'calls':len(v),'p50':round(statistics.median(v),2),'p95':round(sorted(v)[math.ceil(.95*len(v))-1],2)} for k,v in durations.items()}
 observed.update({'seed':o.seed,'source':sent,'two_departments':[a1,a2],'protected_document':doc,'concurrent_receipts':[x['status'] for x in twice],'events_at_restore':len(before),'restore_projection_equal':True,'counts':dict(counts)})
 o.out.parent.mkdir(exist_ok=True,parents=True);o.out.write_text(json.dumps(observed,ensure_ascii=False,indent=2)+'\n');print(json.dumps(observed,ensure_ascii=False))
