"""Single disposable 24-person world, 135 game minutes, serial processes only.
Tests real job/roster transfer, not previously earned salaries or natural hiring prevalence.
"""
import argparse,json,subprocess,tempfile,os
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('cli',type=Path);p.add_argument('fixture',type=Path);p.add_argument('--seed',type=int,default=132047);p.add_argument('--output',type=Path);a=p.parse_args()
cli,fixture=str(a.cli.resolve()),str(a.fixture.resolve())
def run(args,obj=None):
 r=subprocess.run(args,input=json.dumps(obj,ensure_ascii=False) if obj is not None else None,capture_output=True,text=True,timeout=35);assert not r.returncode,r.stderr
 return json.loads(r.stdout)
with tempfile.TemporaryDirectory(prefix='132-short-job-transfer-') as tmp:
 db=str(Path(tmp)/'one.db');setup=run([fixture,'setup',db,str(a.seed)]);owners=setup['ids'][:3];companies=[next(c for c in setup['companies'] if c['owner']==i) for i in owners]
 def native():return run([fixture,'snapshot',db])
 def person(s,i):return next(x for x in s['residents'] if x['id']==i)
 def firm(s,i):return next(x for x in s['companies'] if x['id']==i)
 def api(v):return run([cli,'vacancies','--db',db],v)
 s=api({'type':'enable'});scope=s['scope'];eligible={r['id'] for r in s['people']};initial=native();actor=next(r['id'] for r in initial['residents'] if r['id'] in eligible and r['id'] not in owners and r['city']==companies[0]['city'] and r['city']!=companies[1]['city'] and r['employer'] is None);home=person(initial,actor)['city']
 def act(i,t,**arg):
  rev=api({'type':'status'})['revision'];return api({'type':'act','request':{'scope':scope,'revision':rev,'id':f'short.{rev}','actor':i,'op':dict(type=t,**arg)}})['event']
 def view(i,site):return api({'type':'view','scope':scope,'actor':i,'site':site})
 def job(i,wage,site):
  c=companies[i];m='remote' if c['city']!=home else 'onsite';return act(owners[i],'post',terms={'site':site,'company':c['id'],'city':c['city'],'mode':m,'wage_minor':wage,'duties':'Вымышленные испытания макетов','title':'Инициативная ставка '+str(wage)})
 def interview(i,app):
  act(owners[i],'interview',application=app);run([fixture,'advance',db,'45']);return act(owners[i],'offer',application=app)
 act(actor,'resume',summary='Городские макеты\nОткрыт к удалённой работе')
 old,winner,loser=companies;previous=job(0,1600000,'indeed');app0=act(actor,'apply',vacancy=previous);interview(0,app0);act(actor,'sign',application=app0)
 assert person(native(),actor)['employer']==old['id']
 opening1=job(1,1800000,'indeed');opening2=job(2,1650000,'linked_in')
 if os.environ.get('AIWORLD_44_CASE') != 'supported':
  before_control=native(); prev=api({'type':'status'})['revision']
  try:act(actor,'apply',vacancy=opening1)
  except AssertionError as err:
   assert 'Недоступно по правилам профессии №44' in str(err),str(err)
  else:raise AssertionError('cross-city consulting application unexpectedly accepted')
  assert native()==before_control and api({'type':'status'})['revision']==prev
  print(json.dumps({'seed':a.seed,'experiment':'unmodified consulting firms','actor':actor,'home':home,'remote_company':winner['city'],'revision_before_and_after':prev,'old_employer':old['id'],'new_employer':None,'result':'cross-city application refused by vocation::eligible; no native state or revision change'}))
  raise SystemExit(0)
 app1=act(actor,'apply',vacancy=opening1);app2=act(actor,'apply',vacancy=opening2)
 offer1=interview(1,app1);offer2=interview(2,app2);before=native()
 assert person(before,actor)['employer']==old['id'] and person(before,actor)['wage']==1600000
 assert all(next(x for x in view(actor,site)['applications'] if x['id']==aid)['stage']=='offered' for aid,site in ((app1,'indeed'),(app2,'linked_in')))
 signature=act(actor,'sign',application=app1);after=native();person_after=person(after,actor)
 assert person_after['employer']==winner['id'] and person_after['wage']==1800000 and person_after['city']==home
 assert str(actor) not in firm(after,old['id'])['staff'] and firm(after,winner['id'])['staff'][str(actor)]==1800000 and firm(before,loser['id'])==firm(after,loser['id'])
 assert all(person(before,r['id'])['cash']==r['cash'] for r in after['residents'])
 assert all(firm(before,c['id'])['cash']==c['cash'] for c in after['companies'])
 assert next(x for x in view(actor,'linked_in')['applications'] if x['id']==app2)['stage']=='lapsed'
 assert after['now']-initial['now']==135
 result={'seed':a.seed,'real_game_minutes':135,'simulated_residents':len(initial['residents']),'candidate':actor,'home_city':home,'remote_firm_city':winner['city'],'source_employer':old['id'],'selected_employer':winner['id'],'other_employer':loser['id'],'offers':[offer1,offer2],'signature':signature,'all_observed_balances_unchanged_on_signature':True,'old_roster_removed':True,'new_roster_wage':1800000,'remaining_offer':'lapsed','previous_salary_payment':'not measured in this short case','mode':'R6 mock provider; production CLI, Judge, real scheduler and fresh DB; no external accounts'}
 if a.output:a.output.write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps(result))
