"""Independent offline integration check; all actors, apps, journals and money are simulated."""
import argparse, concurrent.futures, hashlib, itertools, json, os, pathlib, sqlite3, subprocess
p=argparse.ArgumentParser();p.add_argument('--dir',type=pathlib.Path,required=True);p.add_argument('--catalog',required=True);p.add_argument('--game',required=True);p.add_argument('--seed',type=int,required=True);args=p.parse_args()
out=args.dir;out.mkdir(exist_ok=False);db=out/'local.db';P={'owner':1,'work':65001};B=5;C=7;price=4771; ids=itertools.count();e=dict(os.environ,AIWORLD_APPSTORES='1')
def run(argv,obj=None,ok=True,env=e):
 r=subprocess.run(list(map(str,argv)),text=True,input=None if obj is None else json.dumps(obj),capture_output=True,env=env); assert (r.returncode==0)==ok,(argv,obj,r.stdout,r.stderr);return r
def events():
 with sqlite3.connect(db) as c: return list(c.execute('select seq,t,kind,subject,payload from events order by seq'))
def view(principal=None):
 a=[args.catalog,'--db',db,'view','--owner',1,'--work',P['work']]
 return json.loads(run(a+([] if principal is None else ['--my',principal])).stdout)
def req(who,kind,cost=0,**kw):
 v=view(who);return {'snapshot':v['snapshot'],'actor':who,'approved_minor':cost,'product':P,'request_id':f'qa149x{next(ids)}','world_id':v['world_id'],'revision':v['revision'],'now':v['now'],'intent':dict(kind=kind,**kw)}
def do(r,confirm=True,ok=True,who=None):
 a=[args.catalog,'--db',db,'god','--actor',r['actor'] if who is None else who]+(['--confirm'] if confirm else []);x=run(a,r,ok);return json.loads(x.stdout if ok else x.stderr)
def reject(r,contains=None,**kw):
 before=events();x=do(r,ok=False,**kw);assert x['accepted']==False and before==events();assert contains is None or contains in x['reason'],x;return x['reason']
def intent(who,kind,**kw):return do(req(who,kind,**kw))
def ledgers():
 return {i:view(i)['mine']['balance_minor'] for i in [1,B,C]}
def audience():return view()['shop']['known_unique_users']
def build(v,rem):return dict(version=v,build=dict(orchard=True,droid=True,min_level=1,reminders=rem))
def inst(v,c,allow):return dict(version=v,channel=c,allow_reminders=allow)
def query_edition(version):
 return json.loads(run([args.catalog,'--db',db,'edition','--owner',1,'--work',P['work'],'--version',version]).stdout)
run([args.game,'new','--db',db,'--residents',12,'--seed',args.seed])
# Controlled fixture: inject a genuinely published R6 work; all remaining operations use product CLI.
with sqlite3.connect(db) as c:
 t=int(c.execute("select value from meta where key='now'").fetchone()[0]);w=dict(id=P['work'],kind="app",title="Independent seed "+str(args.seed),quality=76.5,months_left=0,published=t,income_minor=0);ev=dict(type='effects',id=1,cause='QA controlled fixture',effects=[[1,dict(type='start_work',work=w)]]);c.execute("insert into events(t,kind,subject,payload) values(?,?,?,?)",(t,'effects',1,json.dumps(ev)))
initial=ledgers();intent(1,'open_shop',price_minor=price);intent(1,'release',**build(1,False))
for ch in ['app_store','independent']:intent(1,'list',channel=ch,version=1)
for who in (B,C):intent(who,'device',device=dict(os='orchard',level=2))
notify=intent(1,'publish_note',text='Вымышленный маршрут: тест Q149.'); n=events();v=view();assert audience()==0 and v['mine'] is None and 'Вымышленный маршрут' not in json.dumps(v,ensure_ascii=False) and n==events()
a=req(B,'install',cost=price,**inst(1,'independent',False));n=events();preview=do(a,False);assert preview['quoted_minor']==price and not preview['accepted'] and n==events() and ledgers()==initial
reject({k:v for k,v in a.items() if k!='snapshot'});reject(a,who=C);reject(a|{'approved_minor':price-1});assert not view(B)['mine']['licensed']
with concurrent.futures.ThreadPoolExecutor(2) as pool: replies=list(pool.map(do,[a.copy(),a.copy()]))
assert sorted(x['new_charge_minor'] for x in replies)==[0,price] and len({x['event_ref'] for x in replies})==1 and audience()==0
after=ledgers();assert after=={1:initial[1]+price,B:initial[B]-price,C:initial[C]}
web=intent(B,'open_web');cl=intent(B,'open_client');assert web['page']==cl['page'] and web['page']['source_seq']==notify['event_ref'] and audience()==1
reject(req(B,'install',**inst(1,'app_store',False)));switch=intent(B,'switch',**inst(1,'app_store',False));assert not switch['new_charge_minor'] and audience()==1 and ledgers()==after
intent(1,'release',**build(2,True));intent(1,'list',channel='app_store',version=2);intent(1,'list',channel='independent',version=2)
before=view(B);reject(req(B,'install',**inst(2,'app_store',False)));reject(req(B,'switch',**inst(2,'independent',False)));reject(req(B,'reminder'));assert view(B)==before
assert intent(B,'open_client')['page']==web['page']; assert do(a)['new_charge_minor']==0
assert intent(B,'install',**inst(2,'app_store',True))['new_charge_minor']==0;assert intent(B,'reminder')['accepted'];assert view(B)['mine']['client']['allow_reminders']
assert intent(B,'switch',**inst(2,'independent',True))['new_charge_minor']==0;assert audience()==1 and ledgers()==after
stale=req(B,'open_client');intent(1,'delist',channel='independent',version=2);assert intent(B,'open_client')['page']==web['page']
rec=intent(1,'recall',version=2);reject(stale);reject(req(B,'open_client'));reject(req(B,'reminder'));reject(req(C,'install',cost=price,**inst(2,'app_store',True)))
old=query_edition(2);assert old['listed_in']==[] and old['recalled_seq']==rec['event_ref'] and old['requirements']['reminders']
assert view(B)['mine']['recalled'] and view(C)['mine']['licensed']==False and audience()==1
assert intent(B,'remove')['accepted'];assert view(B)['mine']['client'] is None and view(B)['mine']['licensed']
assert intent(B,'install',**inst(1,'app_store',False))['new_charge_minor']==0;assert intent(B,'open_client')['page']==web['page'];reject(req(B,'reminder'))
n=events(); assert not do(a)['new_charge_minor'] and n==events()
paid=[json.loads(x[4])['record'] for x in events() if x[2]=='appstores_v1' and json.loads(x[4])['record']['paid_minor']];assert len(paid)==1 and paid[0]['paid_minor']==price and paid[0]['request']==a
run([args.game,'report','--db',db]); assert events()==n and ledgers()==after and audience()==1
# Logical SQLite backup must read; request from former physical path must not cause any new writes; fresh order zero.
original=db;db=out/'reopened-copy.db'
with sqlite3.connect(original) as src, sqlite3.connect(db) as dst:src.backup(dst)
assert ledgers()==after and view(B)['mine']['client']['version']==1 and audience()==1 and query_edition(2)['listed_in']==[]
assert reject(a);assert intent(B,'open_web')['new_charge_minor']==0 and ledgers()==after and audience()==1
# Normal owner workflow: two save histories of identical length/clock; restore one over the original file.
db=original; alternate=out/'alternate.db'
with sqlite3.connect(original) as src,sqlite3.connect(alternate) as dst:src.backup(dst)
intent(1,'publish_note',text='Открытая версия маршрута А'); pending=req(C,'open_web',cost=price); old_inode=original.stat().st_ino
db=alternate;intent(1,'publish_note',text='Восстановленная версия маршрута Б')
with sqlite3.connect(alternate) as src,sqlite3.connect(original) as dst:src.backup(dst)
db=original;restored=view(C); assert original.stat().st_ino==old_inode
assert (restored['revision'],restored['now'],restored['world_id'])==(pending['revision'],pending['now'],pending['world_id'])
assert restored['snapshot']!=pending['snapshot'] and not restored['mine']['licensed']
old_bal=ledgers();assert reject(pending);assert ledgers()==old_bal and not view(C)['mine']['licensed']
fresh=intent(C,'open_web',cost=price);assert fresh['page']['note']=='Восстановленная версия маршрута Б' and fresh['new_charge_minor']==price and audience()==2
assert ledgers()=={1:old_bal[1]+price,B:old_bal[B],C:old_bal[C]-price}
print(json.dumps(dict(stale_order_after_inplace_restore_rejected=True,second_resident_fresh_receipt=price,seed=args.seed,scope='local owner CLI; synthetic prepublished work; fresh process on each invocation',ledger_before=initial,ledger_after=after,price_minor=price,payments=len(paid),race=[(x['reason'],x['new_charge_minor'],x['event_ref']) for x in replies],readers_after_install=0,unique_readers_after_two_stores_and_web=1,original_journal_rows=len(n),recalled_seq=old['recalled_seq'],released_seq=old['released_seq'],declined_both_upgrade_and_switch=True,old_client_after_decline=1,backup_reopens=True,old_request_on_copy_rejected=True,reinstalled_without_charge=True,read_only_report_reopened=True),ensure_ascii=False))
