"""Targeted no-hire case: a real employer rejects an interviewed applicant. No simulation clock advance."""
import json,subprocess,tempfile,sys
from pathlib import Path
cli,fx=[str(Path(x).resolve()) for x in sys.argv[1:3]];out=Path(sys.argv[3])
def run(argv,data=None):
 r=subprocess.run(argv,input=json.dumps(data,ensure_ascii=False) if data else None,text=True,capture_output=True,timeout=20);assert not r.returncode,r.stderr;return json.loads(r.stdout)
with tempfile.TemporaryDirectory(prefix='132-no-hire-') as tmp:
 db=Path(tmp)/'seeded.db';seed=132071
 scenario=run([fx,'setup',str(db),str(seed)]);recruiter,candidate=scenario['ids'][0],scenario['ids'][4]
 co=next(c for c in scenario['companies'] if c['owner']==recruiter)
 def call(d):return run([cli,'vacancies','--db',str(db)],d)
 s=call({'type':'enable'});scope=s['scope']
 def act(actor,t,**keys):
  rev=call({'type':'status'})['revision'];return call({'type':'act','request':{'scope':scope,'revision':rev,'id':'case.'+str(rev),'actor':actor,'op':dict(type=t,**keys)}})['event']
 def view(actor):return call({'type':'view','scope':scope,'actor':actor,'site':'indeed'})
 def snapshot():return run([fx,'snapshot',str(db)])
 baseline=snapshot();birth_city=next(r['city'] for r in baseline['residents'] if r['id']==candidate)
 # Keep the originally rejected cross-city onsite case as a negative control and then
 # publish an explicitly remote job if the actual geography requires it. Move nobody.
 cv='Первая строка\nВторая строка'
 resume=act(candidate,'resume',summary=cv);opening=act(recruiter,'post',terms={'site':'indeed','company':co['id'],'title':'Макетчик','duties':'Строить макеты\nПроверять размеры','mode':'onsite','city':co['city'],'wage_minor':1000000})
 denied_mismatch=False
 if birth_city!=co['city']:
  rev=call({'type':'status'})['revision']
  msg={'type':'act','request':{'scope':scope,'revision':rev,'actor':candidate,'id':'onsite.geography','op':{'type':'apply','vacancy':opening}}}
  denied=subprocess.run([cli,'vacancies','--db',str(db)],input=json.dumps(msg),text=True,capture_output=True,timeout=20)
  assert denied.returncode and 'город' in denied.stderr and call({'type':'status'})['revision']==rev
  denied_mismatch=True
  opening=act(recruiter,'post',terms={'site':'indeed','company':co['id'],'title':'Удалённый макетчик','duties':'Проектировать макеты','mode':'remote','city':co['city'],'wage_minor':1000000})
 app=act(candidate,'apply',vacancy=opening);meeting=act(recruiter,'interview',application=app)
 assert view(recruiter)['applications'][0]['cv']==cv and view(candidate)['applications'][0]['stage']=='interviewed'
 refusal=act(recruiter,'reject',application=app)
 employer=view(recruiter);reader=view(candidate);assert employer['applications'][0]['stage']=='rejected' and employer['applications'][0]['cv'] is None
 assert reader['applications'][0]['cv']==cv and reader['applications'][0]['stage']=='rejected'
 assert employer['jobs'][0]['open'] and snapshot()==baseline
 result={'seed':seed,'firm':co['id'],'recruiter':recruiter,'candidate':candidate,'candidate_city':birth_city,'company_city':co['city'],'invalid_onsite_rejected':denied_mismatch,'actual_protocol':'Judge-founded firm, native Rust CLI, 45-minute reserved interview followed by explicit employer rejection before simulation advances','events':dict(resume=resume,opening=opening,apply=app,interview=meeting,rejected=refusal),'no_hire':True,'entire_native_roster_wage_cash_unchanged':True,'applicant_can_read_own_history':True,'terminal_CV_hidden_from_recruiter':True,'opening_remains_available_for_others':True}
 out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
