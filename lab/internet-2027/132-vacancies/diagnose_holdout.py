"""Keep the original full acceptance unchanged. If it fails, report exactly the native state
and company closure events that preceded failure, and prove a denied post did not change the log.
Does not resurrect companies, switch seed or reinterpret a blocked scenario as a complete pass.
"""
import argparse,hashlib,json,sqlite3,subprocess,sys,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('cli',type=Path);p.add_argument('fixture',type=Path);p.add_argument('seed',type=int);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
cli,fix=map(lambda x:str(x.resolve()),[a.cli,a.fixture]);check=Path(__file__).with_name('check.py')
with tempfile.TemporaryDirectory(prefix='132-diagnosis-') as t:
 d=Path(t);db=d/'world.db';run=subprocess.run([sys.executable,str(check),cli,fix,str(a.seed),'--keep',str(d)],text=True,capture_output=True,timeout=240)
 snapshot=json.loads(subprocess.check_output([fix,'snapshot',str(db)],text=True,timeout=30))
 with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:
  closures=[{'seq':seq,'minute':minute,'entry':json.loads(payload)} for seq,minute,payload in c.execute("select seq,t,payload from events where kind='business_closed' order by seq")]
  days=c.execute("select value from meta where key='now'").fetchone()[0]
 if run.returncode==0:
  result={'seed':a.seed,'original_full_acceptance':'completed_on_rerun','output':json.loads(run.stdout),'warning':'original failed observation retained separately'}
 else:
  last=run.stderr.strip().splitlines()[-1];old,remote,other=snapshot['companies'][:3]
  result={'seed':a.seed,'original_full_acceptance':'failed_not_counted','last_error':last[last.rfind("'Error:"):] if "'Error:" in last else last[-220:],'now_minute':int(days),'native_companies':snapshot['companies'],'native_closures':closures,'did_not_replace_employer_or_seed':True}
  if not remote['open']:
   # Repeat the actual disallowed action with an otherwise valid *fresh* ticket.
   def api(r):return subprocess.run([cli,'vacancies','--db',str(db)],input=json.dumps(r),text=True,capture_output=True,timeout=12)
   def state():
    with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:
     rows=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall();return len(rows),hashlib.sha256(repr(rows).encode()).hexdigest()
   status=json.loads(api({'type':'status'}).stdout);prev=state()
   denied=api({'type':'act','request':{'id':'closed.firm.holdout','scope':status['scope'],'revision':status['revision'],'actor':remote['owner'],'op':{'type':'post','terms':{'site':'indeed','company':remote['id'],'city':remote['city'],'mode':'remote','title':'Открытие после закрытия','duties':'Проверка запрета','wage_minor':3550000}}}})
   assert denied.returncode and 'нет открытой компании' in denied.stderr and prev==state()
   result['closed_employer_rejected_without_mutation']=True;result['at_revision']=prev[0]
 a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False))
