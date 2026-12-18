import argparse,copy,os,tempfile,unittest
from pathlib import Path
import build
C=os.environ.get('INPUT234');O=os.environ.get('INPUT245')
class Reconciliation(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.base=build.gather({'234':C,'245':O} if C and O else None,os.environ.get('REPO','.'))
 def bad(self,edit,reason):
    src=copy.deepcopy(self.base);edit(src)
    with self.assertRaisesRegex(ValueError,reason):build.build(src)
 def test_denominators(self):
    v=build.build(self.base)
    self.assertEqual([len(v['primary']),len(v['open'])],[12,192])
    self.assertEqual(sum(x['tokens'] for x in v['primary']),429)
    self.assertEqual(sum(x['grade']=='feasible' for x in v['primary']),1)
    self.assertEqual(sum(x['grade']=='pass' for x in v['open']),3)
    self.assertEqual(sum(x['rule']=='StopIteration' for x in v['open']),192)
    self.assertEqual(sum(x['stage']=='error' for x in v['open']),1)
    self.assertEqual(sum(x['stage']=='unstarted' for x in v['open']),183)
    self.assertEqual(sum(x['stage']=='real' and x['lang']=='uk' for x in v['open']),4)
    self.assertEqual(len({(x['family'],x['lang']) for x in v['open']}),96)
 def test_failed_rule_is_not_generation(self):
    v=build.build(self.base)['primary'];self.assertEqual(sum(x['rule']=='error' for x in v),10)
 def test_duplicate(self):self.bad(lambda s:s['245/evidence/model.jsonl'].append(s['245/evidence/model.jsonl'][0]),'duplicate')
 def test_unrecognized(self):self.bad(lambda s:s['245/evidence/intents.jsonl'][0].update(case_id='other'),'open IDs')
 def test_no_hidden_secondary(self):self.bad(lambda s:s['234/evidence/attempts.jsonl'][0].update(repeat=1),'primary provenance')
 def test_fixture_cannot_claim_model(self):self.bad(lambda s:s['234/evidence/attempts.jsonl'][0].update(actor='fixture'),'primary provenance')
 def test_corroborated_raw(self):self.bad(lambda s:s['245/load12-cards.jsonl'][0].update(raw_model='substitute'),'independent primary')
 def test_dispatch_hash(self):self.bad(lambda s:s['245/evidence/intents.jsonl'][0].update(prompt_sha256='a'*64),'model source')
 def test_cost(self):self.bad(lambda s:s['234/evidence/attempts.jsonl'][0].update(cost={'minor':1,'currency':'USD'}),'primary cost')
 def test_not_game(self):self.bad(lambda s:s['245/evidence/screen-001-024.jsonl'][0].update(engine_event=9),'game evidence')
 def test_not_count_replay(self):self.bad(lambda s:s['234/evidence/replay.json'].update(counted_as_primary=True),'separate replay')
 def test_changed_weight(self):self.bad(lambda s:s['245/evidence-index.json']['weight'].update(quant_revision='f'*40),'weight source')
if __name__=='__main__':unittest.main()
