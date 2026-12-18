import json,unittest,copy
from pathlib import Path
from lab import *
from export216 import build
class Cases(unittest.TestCase):
 def test_labels(self):
  p,k=build();self.assertEqual((len(p),len(k),len({x['case_id'] for x in p})),(96,96,96))
  self.assertTrue(all(not ({'outcome','oracle_version','allowed_outcomes'}&x.keys()) for x in p))
 def test_consent_scopes(self):
  c=Consent();c.reply('a','b','meet','yes');c.reply('b','a','work','yes');self.assertFalse(c.both('a','b','meet'));c.reply('b','a','meet','yes');self.assertTrue(c.both('a','b','meet'));c.reply('b','a','meet','withdraw');self.assertFalse(c.both('a','b','meet'))
 def test_effective_consent(self):
  c=Consent();c.reply('a','b','visit','yes');c.reply('b','a','visit','yes',3);c.reply('b','a','visit','withdraw',6)
  self.assertEqual([c.both('a','b','visit',t) for t in (2,3,5,6)],[False,True,True,False])
  with self.assertRaises(ValueError):c.reply('b','a','visit','yes',4)
 def test_cowork_after_revocation(self):
  r=generate()[7]['result']['observables'];self.assertEqual(r,{'work_both':True,'date_both':False})
 def test_distinct_contact(self):
  r=generate()[4]['result']['observables'];self.assertTrue(r['contact']);self.assertFalse(r['date'])
 def test_unwanted_are_not_failed_dates(self):
  self.assertEqual(generate()[10]['result']['relation'],'chosen_solitude')
 def test_bad_intervention(self):
  with self.assertRaises(ValueError):evaluate(CASES[0],{'project_open':1})
 def test_no_double_book(self):
  d=Day();self.assertTrue(d.book('a',0,'work'));self.assertFalse(d.book('a',0,'care'));self.assertEqual(d.counts()['a']['care'],0)
 def test_source_time_and_visibility(self):
  d=Day();d.event('receipt','issuer',['b'],1);self.assertFalse(d.knows('a','receipt',1));self.assertFalse(d.knows('b','receipt',0));self.assertTrue(d.knows('b','receipt',1))
 def test_care_gap(self):
  a,b=generate()[15:17];self.assertEqual([x['result']['observables']['uncovered_minutes'] for x in [a,b]],[0,60]);self.assertEqual(a['result']['minutes']['a']['leisure']+60,b['result']['minutes']['a']['leisure'])
 def test_access_not_ability(self):
  a,b,c=generate()[42:45];self.assertEqual(a['result'],c['result']);self.assertEqual((a['result']['observables']['arrived'],b['result']['observables']['arrived']),(2,1))
 def test_stale_or_future_appeal(self):
  a,b=generate()[33:35];self.assertEqual([x['result']['observables']['decision_version'] for x in (a,b)],['v1','v2'])
 def test_duplicate_json(self):
  with self.assertRaises(ValueError):strict('{"x":0,"x":1}')
 def test_missing_row(self):
  with self.assertRaises(ValueError):check(generate()[:-1])
 def test_false_consent(self):
  r=generate();r[4]['result']['observables']['date']=True
  with self.assertRaises(ValueError):check(r)
 def test_core_corruptions(self):
  raw=strict(Path('core.json').read_text());core(raw)
  for arm,path,value in [('project_yes',('actions',2,'actor'),3),('project_no',('actions',1,'ok'),0),('project_no',('actions',1,'minutes'),4),('club_yes',('mid',0,'members'),[1,2]),('life',('after','actors',1,'inbox'),[]),('club_yes',('reopened',),False)]:
   with self.subTest(arm=arm,path=path):
    r=copy.deepcopy(raw);v=r[arm]
    for k in path[:-1]:v=v[k]
    v[path[-1]]=value
    with self.assertRaises(ValueError):core(r)
 def test_actual_game_invariant(self):
  """Known failure; explicit red gate provided by acceptance.py (separate from harness tests)."""
  r=strict(Path('core.json').read_text())['life'];self.assertFalse(r['after']['actors'][0]['alive']);self.assertTrue(r['actions'][0]['ok'])
if __name__=='__main__':unittest.main()
