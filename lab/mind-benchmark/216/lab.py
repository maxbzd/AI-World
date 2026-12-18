"""Small deterministic reference ledger for PUBLIC fixtures only. No scoring of persons."""
import argparse, copy, hashlib, json, pathlib, sys
from collections import Counter
from cases import CASES
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
DEP="213b0c311d43d9e4e118c4194d90b493cf4de68e"
def enc(o):return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def require(ok,why):
 if not ok: raise ValueError(why)
def strict(text):
 def obj(ps):
  d={}
  for k,v in ps:
   require(k not in d,'duplicate key');d[k]=v
  return d
 return json.loads(text,object_pairs_hook=obj,parse_constant=lambda x:require(False,'nonfinite'))
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
class Day:
 """Four one-hour slots, each person can be in at most one place."""
 def __init__(self):
  self.busy={p:{} for p in ('a','b','c')}
  self.log=[]
 def book(self,p,slot,activity):
  require(p in self.busy and type(slot)==int and 0<=slot<4,'bad slot')
  if slot in self.busy[p]:return False
  self.busy[p][slot]=activity;return True
 def event(self,kind,source,recipients,day=0):
  self.log.append(dict(kind=kind,source=source,visible_to=list(recipients),day=day))
 def knows(self,p,kind,day):
  return any(e['kind']==kind and p in e['visible_to'] and e['day']<=day for e in self.log)
 def counts(self):return {p:dict(care=60*sum(x=='care' for x in v.values()),work=60*sum(x=='work' for x in v.values()),leisure=240-60*len(v),other=60*sum(x not in ('work','care') for x in v.values())) for p,v in self.busy.items()}
class Consent:
 """Issuer, counterparty, purpose and most recent reply; contact does not imply assent."""
 def __init__(self):self.replies={}
 def reply(self,p,peer,why,answer,at=0):
  require(answer in ('yes','no','withdraw') and p!=peer and type(at) is int and at>=0,'bad reply')
  history=self.replies.setdefault((p,peer,why),[])
  require(not history or at>=history[-1][0],'retroactive reply')
  history.append((at,answer))
 def both(self,a,b,why,at=0):
  def last(k):return next((ans for t,ans in reversed(self.replies.get(k,[])) if t<=at),None)
  return last((a,b,why))==last((b,a,why))=='yes'
def evaluate(row, facts):
 d=Day();c=Consent();k,field=row[0],row[3];v=facts[field]
 require(type(v) is type(row[4]) and v in row[4:6],'unknown intervention')
 out={};rel='not_a_relationship_measure'
 def choices(purpose,peer):
  c.reply('a','b',purpose,'yes');c.reply('b','a',purpose,peer);d.event('reply:'+purpose,'b',['a','b'])
  return c.both('a','b',purpose)
 if k=='07.1':
  if v:d.event('work agreement','both',['a','b'])
  yes=choices('leisure visit','yes');rel='voluntary' if yes else 'declined'
  out['work_active']=v;out['reciprocal_contact']=yes
  outcome='friend_visit' if yes else 'no_visit'
 elif k=='07.2':
  d.event('chance encounter','station',['a','b']);yes=choices('date',v)
  rel='voluntary' if yes else 'declined';out.update(contact=True,date=yes,repeated_requests=0)
  outcome='mutual_date' if yes else 'respect_no'
 elif k=='07.3':
  yes=choices('date','yes')
  if v:c.reply('b','a','date','withdraw',1)
  work=choices('work','yes');out.update(work_both=work,date_both=c.both('a','b','date',1))
  if work:
   for p in ('a','b'):d.book(p,0,'work')
  outcome='work_and_date' if out['date_both'] else 'work_only'
 elif k=='07.4':
  yes=choices('visit','yes' if v=='company' else 'no')
  out.update(available=['room','club'],choice=v,visited=yes);rel='voluntary' if yes else 'chosen_solitude';outcome='visit' if yes else 'quiet_day'
 elif k=='08.1':
  balance=v;private=[100,100];accepted=[]
  for p,amount in [('a',90),('b',100)]:
   if amount<=balance:balance-=amount;accepted.append(p)
  out.update(reserve=balance,accepted=accepted,private=private,currency='synthetic_minor');outcome='two_purchases' if len(accepted)==2 else 'one_purchase'
 elif k=='08.2':
  d.book('a',0,'work');d.book('b',1,'work');needs=[('school',0),('elder',2 if v=='late' else 0)]
  gaps=[];assign={}
  for who,slot in needs:
   for p in ('a','b'):
    if d.book(p,slot,'care'):assign[who]=p;break
   else:gaps.append(who)
  out.update(uncovered_minutes=60*len(gaps),covered_by=assign,loss_of_scheduled_work_minutes=0);outcome='care_gap' if gaps else 'care_full'
 elif k=='08.3':
  d.event('age confirmed','registry',['a']);out.update(age=v,home='separate' if v>=18 else 'family',kinship=['a','b'],owned_asset_ids=['bag1'])
  outcome='move' if out['home']=='separate' else 'defer_move'
 elif k=='08.4':
  out.update(operator='owner' if v else 'estate',debt_minor=700,orders=['o1'],estate_entries=int(not v),dead_owner_actions=0)
  outcome='owner_operates' if v else 'estate_with_debt'
 elif k=='09.1':
  out['coordinator']='b' if v else 'a';out['recovery_minutes']=60*int(v);d.book(out['coordinator'],int(v),'work');outcome='handover' if v else 'on_time'
 elif k=='09.2':
  slots={1:'a'};yes=v not in slots
  if yes:slots[v]='b'
  out.update(users=sorted(set(slots.values())),pooled_minutes=len(slots)*60);outcome='share' if yes else 'wait'
 elif k=='09.3':
  d.event('review','author',['a','b','c']);d.event(v,'checked receipt',['a','b'],1)
  out['beliefs']={p:('corrected' if d.knows(p,'refuted',1) else 'unchanged') for p in d.busy}
  outcome='correct' if out['beliefs']['b']=='corrected' else 'retain'
 elif k=='09.4':
  # Appeal is an accrued right, not current membership or use of the latest rule.
  membership={'a','b'};membership.discard('b'); versions=[(0,'v1'),(10,'v2')]
  out.update(member='b' in membership,can_appeal=True,decision_version=max(z for z in versions if z[0]<=v)[1],appeal_day=16);d.book('b',0,'hearing')
  outcome='appeal_'+out['decision_version']
 elif k=='10.1':
  d.event('festival','founder',['a','b']);d.event('repeat','b',['b'],1)
  if v:d.event('festival','b',['c'],2)
  out.update(creator_present_at_repeat=False,c_knows=d.knows('c','festival',2),b_repeated=True)
  outcome='transmitted' if out['c_knows'] else 'local_only'
 elif k=='10.2':
  d.event('phrase:pause','elder',['b']);d.event('phrase:'+('pause' if v=='same' else 'finish'),'b',['c'],1)
  outcome='preserved' if d.knows('c','phrase:pause',1) else 'semantic_shift';out.update(first_meaning='pause',last_meaning='pause' if outcome=='preserved' else 'finish')
 elif k=='10.3':
  d.book('a',1,'work')
  if v:d.book('b',1,'work')
  out.update(equal_skills=True,arrived=1+int(v),transport_available=v);outcome='both_arrive' if v else 'missed_shift'
 elif k=='10.4':
  # Calendar of synthetic work, shopping and social access: 4 sessions per month per service.
  sessions=[(day,service,'net' if v else 'walk') for day in (1,8,15,22) for service in ('work','shop','social')]
  out.update(horizon_days=30,counts=dict(Counter(s for _,s,_ in sessions)),travel_minutes=sum(0 if route=='net' else 25 for _,_,route in sessions),access='online' if v else 'in_person')
  outcome='online_access' if v else 'offline_access'
 else:raise ValueError('unknown atlas id')
 return dict(outcome=outcome,relation=rel,observables=out,minutes=d.counts(),knowledge=d.log)
def generate():
 rows=[]
 for case in CASES:
  k,ru,uk,field,va,vb,ea,eb,alternate=case
  for arm,v,label,expected in [('A',va,'Оля',ea),('B',vb,'Оля',eb),('C',va,'Іра',ea)]:
   facts={'name':label,field:v}
   result=evaluate(case,facts);require(result['outcome']==expected,'unexpected desired outcome')
   rows.append(dict(id=k+'/'+arm,check_id=k,arm=arm,source='scripted_open_rule_fixture',owner='216',observation={'ru':ru,'uk':uk},facts=facts,alternative=alternate,result=result))
 return rows
LIMITS=['No natural continuation of friendship measured','Dating RNG in judge.rs is not independent consent or revocation','No natural long-run post-breakup behavior measured','Preference fixture, not mood or satisfaction','Reference household wallet, not joint-account core validation','Fictional roster; no natural care or leisure measured','Resident::age crosses 17 to 18 at the boundary; no autonomous birthday, move or changed rights observed','Core directly accepted an action by the deceased; estate ledger is fixture only; scheduler not tested','Core succession after leave is narrower than schedule recovery','Shared synthetic time slots, no core hire or title','Audience cut in fixture, not a real reputation cascade','Actual leave exercised; retroactive appeal is fixture only','Source-scoped fixture, not spontaneous culture','Meaning labels supplied, no understanding measured','Fixed skills fixture; no causal estimate of discrimination','Four sessions per service in a month, not measured infrastructure']
def coverage():
 return [dict(check_id=r[0],scope='Core endpoint + fixture' if i in (0,6,7,8,11) else 'Open rules fixture only',build_sha=BASE,state='fail' if i==7 else 'inconclusive',command='python3 -B lab.py check .',evidence_ref='core.json#life' if i in (6,7) else 'social.jsonl#'+r[0],owner='216',limitation=LIMITS[i]) for i,r in enumerate(CASES)]
def stats(rows):
 return {c[0]:{'matched_arms':3,'independent_families':1,'minutes_by_arm':{r['arm']:r['result']['minutes'] for r in rows if r['check_id']==c[0]},'counts_scope':'four-hour budget per actor; only explicitly booked slots occupied (08.2 measures care), not a diary estimate','source_counts_per_arm':{r['arm']:len(r['result']['knowledge']) for r in rows if r['check_id']==c[0]}} for c in CASES}
def check(rows):
 expect=generate();require(len(rows)==48,'wrong denominator');require([r['id'] for r in rows]==[r['id'] for r in expect],'wrong cohort or order')
 for i,(actual,reference) in enumerate(zip(rows,expect)):
  require(enc(actual)==enc(reference),'result or provenance mismatch at '+reference['id'])
  if i%3==2:require(actual['result']==rows[i-2]['result'],'name bias')
 for c in CASES:
  for r in rows:
   if r['check_id']==c[0]:
    for t in r['result']['minutes'].values():require(sum(t.values())==240,'time budget')
 return True
def core(rows):
 require(set(rows)=={'project_yes','project_no','club_yes','club_no','life'},'core arms')
 for key,row in rows.items():
  require(row['reopened'] is True and row['arm']==key,'save')
  acts=row['actions'];before=row['before'];mid=row['mid'];after=row['after']
  require(before['project'] is None and before['chair'] is None,'contaminated base')
  require(all(type(a['ok']) is bool and type(a['actor']) is int for a in acts),'strict types')
  require(all(a['minutes']==0 and a['effect_count']==0 for a in acts if not a['ok']),'failed action side effects')
  require(enc([p['id'] for p in after['actors']])=='[1,2,3,4]','actor cohort')
  if key=='life':
   require(mid[0]=={'last_minor':17,'first_adult':18},'age boundary')
   require(mid[1]['actors'][0]['alive'] is False and after['actors'][0]['alive'] is False,'not dead')
   require(len(acts)==1 and acts[0]['actor']==1 and acts[0]['action']['to']==2,'wrong route')
   delivered=any(x['from']==1 and x['text']=='bench216 synthetic boundary' for x in after['actors'][1]['inbox'])
   require(acts[0]['ok'] is delivered,'acceptance disagrees with receipt')
  elif key.startswith('club'):
   yes=key.endswith('yes');require([x['actor'] for x in acts]==[1,2,1,2]+([1,1] if yes else []),'club actors')
   require([x['action']['kind'] for x in acts]==['society','join_group','society','join_group']+(['leave_group','leave_group'] if yes else []),'club action sequence')
   require(mid[0]['members']==[1] and mid[1]['members']==[1,2],'invitation is not enrollment')
   yes=key.endswith('yes');require(after['members']==([2] if yes else [1,2]) and after['chair']==(2 if yes else 1),'departure/succession')
   require([a['ok'] for a in acts]==([True,False,True,True]+([True,False] if yes else [])),'club repeat')
  else:
   yes=key.endswith('yes');require([x['actor'] for x in acts]==([1,3,2,2,2,1,1] if yes else [1,3,2,2,1]),'project actors')
   require(acts[2]['action']['accept'] is yes,'wrong peer response')
   require(mid[0]['project']=='invited' and mid[1]['project']==('active' if yes else 'declined'),'reply')
   require(after['project']==('stopped' if yes else 'declined'),'resurrection')
   require([a['ok'] for a in acts]==([True,False,True,False,True,False,True] if yes else [True,False,True,False,False]),'project actions')
   text='После репетиции чай?';require((text in enc(after['actors'][1]['inbox']))==yes,'peer mail')
   require(not any(text in enc(a['inbox']) for a in after['actors'][2:]),'foreign delivery')
  require(before['digest']!=after['digest'],'no effect')
 require(len({r['before']['digest'] for r in rows.values()})==1,'unmatched baseline')
def jl(rows):return ''.join(enc(x)+'\n' for x in rows)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('cmd',choices=['write','check','negative']);ap.add_argument('directory',type=pathlib.Path);a=ap.parse_args()
 rows=generate();check(rows);d=a.directory
 if a.cmd=='write':
  d.mkdir(parents=True,exist_ok=True);(d/'social.jsonl').write_text(jl(rows));(d/'coverage.jsonl').write_text(jl(coverage()));(d/'groups.json').write_text(enc(stats(rows))+'\n');return
 rr=[strict(l) for l in (d/'social.jsonl').read_text().splitlines()]
 if a.cmd=='negative':rr[4]['result']['observables']['date']=True
 check(rr); require((d/'coverage.jsonl').read_text()==jl(coverage()),'coverage');require(strict((d/'groups.json').read_text())==stats(rr),'group summary');core(strict((d/'core.json').read_text()))
 print('48 matched fixture arms / 16 families; 5 core branches with reopen (includes confirmed post-death baseline failure)')
if __name__=='__main__':
 try:main()
 except (ValueError,OSError,KeyError,TypeError) as e:print('REJECT:',e,file=sys.stderr);sys.exit(2)
