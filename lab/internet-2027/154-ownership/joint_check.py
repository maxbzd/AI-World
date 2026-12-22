"""Real three-way execution in one temporary save. Pre-staged works and firms are clearly attributed."""
import argparse,json,os,subprocess,tempfile,sqlite3
from pathlib import Path
import check as C
p=argparse.ArgumentParser();p.add_argument('--bin-dir',required=True,type=Path);p.add_argument('--stock',required=True,type=Path);p.add_argument('--seed',type=int,default=154001);args=p.parse_args()
bins=args.bin_dir.resolve();stock=args.stock.resolve();game=C.game=bins/'aiworld';C.stock=stock
os.environ.update(AIWORLD_APPSTORES='1',AIWORLD_GROWTH='1')
def run(bin,*cmd,payload=None,nok=False):
 r=subprocess.run([str(bin),*map(str,cmd)],input=json.dumps(payload,ensure_ascii=False) if payload is not None else None,text=True,capture_output=True,timeout=90)
 if nok:assert r.returncode,(cmd,r.stdout);return r.stderr
 return json.loads(C.ok(r))
with tempfile.TemporaryDirectory(prefix='154-joint-') as tmp:
 db=Path(tmp)/'w.db';C.ok(C.proc(stock,'new','--db',db,'--seed',args.seed,'--residents',24))
 city,(s,b,m,u)=C.roles(db);C.seed_fixture(db,city,s,b);d=C.Desk(db); seqs={}
 def found(q,**kw):return run(game,'founding','--db',db,'--json',json.dumps(q,ensure_ascii=False),**kw)
 def fview(a):return found(dict(method='view',actor=a))
 def start(a,key,fail=False):
  v=fview(a);return found(dict(method='act',scope=v['scope'],expected_revision=v['revision'],expected_minute=v['now_minute'],actor=a,product=0,request_id=key,op=dict(kind='start',title=key,form='company',service='count',price_minor=111,company=881)),nok=fail)
 seqs['original_founder150']=start(s,'original-owner')['product']
 def sale(asset,to,price):
  q=d.act(to,'offer',asset=asset,price=price);return d.act(s,'accept',offer=q,approved_price=price)
 def store_view(a):return run(bins/'aiworld-appstores','--db',db,'view','--owner',s,'--work',773,'--my',a)
 def appstore(a,intent,nok=False,approved=0):
  v=store_view(a);return run(bins/'aiworld-appstores','--db',db,'god','--actor',a,'--confirm',payload=dict(actor=a,request_id=f'native-{v["revision"]}-{a}',product=v['product'],world_id=v['world_id'],snapshot=v['snapshot'],revision=v['revision'],now=v['now'],approved_minor=approved,intent=intent),nok=nok)
 seqs['shop149']=appstore(s,dict(kind='open_shop',price_minor=77))['event_ref']
 managed=d.act(s,'launch',title='Мастерская',company=881,work=773,monthly_fee=0)
 seqs['service_sale']=sale(dict(type='app',app=managed),b,400)
 assert 881 in fview(s)['owned_companies'] and 881 not in fview(b)['owned_companies']
 seqs['company_sale']=sale(dict(type='company',company=881),m,140)
 assert 881 not in fview(s)['owned_companies'] and 881 in fview(m)['owned_companies']
 n=C.digest(db);start(s,'former-owner',True);assert C.digest(db)==n
 seqs['new_founder150']=start(m,'current-owner')['product']
 assert seqs['original_founder150'] in [x['id'] for x in fview(s)['agreements']] and fview(b)['agreements']==[]
 seqs['work_right_sale']=sale(dict(type='work_right',author=s,work=773),m,120)
 appstore(s,dict(kind='publish_note',text='Недопустима запись бывшего оператора'),nok=True)
 seqs['new_operator149']=appstore(b,dict(kind='publish_note',text='Публичное объявление оператора'))['event_ref']
 def plan(a):return run(bins/'aiworld-growth','--db',db,'plan','--actor',a,'--max-minor',77,'--policy','balanced')
 def perform(a,q):return run(bins/'aiworld-growth','--db',db,'apply','--actor',a,'--max-minor',77,'--policy','balanced','--confirm',payload=q)
 chosen=None
 for a in range(1,25):
  if a in (s,b,m):continue
  try:q=plan(a).get('ticket')
  except AssertionError:continue # may be a child, away, etc.
  if q:chosen=(a,q);break
 assert chosen,'no voluntary decision; record failing seed rather than inventing an open'
 a,q=chosen;assert q['product']==dict(owner=s,work=773) and q['approved_minor']==77
 bal=lambda a:d.view(a)['cash_minor'];prior=[bal(i) for i in (a,s,b,m)]
 res=perform(a,q);assert res['new_charge_minor']==77 and perform(a,q)['new_charge_minor']==0
 after=[bal(i) for i in (a,s,b,m)];diff=[v-u for u,v in zip(prior,after)]
 assert diff==[-77,0,0,77],diff;seqs['growth_paid_once']=res['event']
 # Distinguish closure from the one-open-per-day policy: use a different eligible resident.
 fresh=None
 for seeker in range(1,25):
  if seeker in (s,b,m,a):continue
  try:before_close=plan(seeker)
  except AssertionError:continue
  if before_close.get('ticket') or before_close.get('eligible_offers',0)>0:fresh=seeker;break
 assert fresh is not None,'no independent pre-closure audience'
 d.act(b,'close_service',app=managed)
 n=C.digest(db);post=plan(fresh);assert post.get('ticket') is None and post.get('eligible_offers')==0,post
 appstore(u,dict(kind='open_web'),nok=True,approved=77);assert n==C.digest(db)
 C.ok(C.proc(game,'report','--db',db));assert seqs['new_founder150'] in [x['id'] for x in fview(m)['agreements']]
 with sqlite3.connect(db) as cx:cx.execute('delete from founding_150_data where seq=?',(seqs['original_founder150'],))
 err=d.raw(dict(method='view',actor=b));assert err.returncode and 'missing founding receipt' in err.stderr,err.stderr
 print(json.dumps(dict(seed=args.seed,founding='0126642822085266357525dc713bcdf193daaa58',growth='5aca0b2758dfc9770318776c12a505d63fe6f9f6',appstores='cfba6949b104835ec9c3340c4cbfc974f41fdc2c',scenario='assigned source work and firms; real negotiated transfer, independent upstream decision, payment, post-close refusal and damaged-sidecar rejection',seqs=seqs,growth_actor=a,unserved_actor_before_and_after_closure=fresh,eligible_after_closure=0,licence_delta_for_buyer_author_operator_holder=diff,retry_debit=0,post_close_extra_events=0),ensure_ascii=False))
