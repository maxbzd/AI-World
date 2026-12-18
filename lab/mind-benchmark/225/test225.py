import copy,json,unittest
from pathlib import Path
from verify import content,strict,run,joint
P=Path(__file__).parent
def dataset():
    return [strict((P/'ux.json').read_text()),strict((P/'chronicles.json').read_text()),[strict(l) for l in (P/'coverage.jsonl').read_text().splitlines()],strict((P/'fixes.json').read_text())]
class EvidenceTests(unittest.TestCase):
    def setUp(self):self.x,self.c,self.rows,self.f=dataset()
    def verify(self):content(self.x,self.c,self.rows,self.f)
    def test_clean(self):self.verify()
    def test_checksum_bytes(self):run(P)
    def test_duplicate_key_json(self):
        with self.assertRaises(ValueError):strict('{"ok":true,"ok":false}')
    def test_nan(self):
        with self.assertRaises(ValueError):strict('{"v":NaN}')
    def test_legacy_payment_relabel(self):
        self.x['checks']['legacy_money']['state']='pass'
        with self.assertRaises(ValueError):self.verify()
    def test_forged_balance(self):
        self.x['checks']['legacy_money']['after_replay_minor']-=1337
        with self.assertRaises(ValueError):self.verify()
    def test_foreign_world_journal(self):
        self.x['checks']['copy_isolation']['unchanged_original_journal_sha256']='0'*64
        with self.assertRaises(ValueError):self.verify()
    def test_drop_month(self):
        self.x['checks']['month_arms']['untreated']['elapsed_game_minutes']-=1440
        with self.assertRaises(ValueError):self.verify()
    def test_repeat_coverage(self):
        self.rows[-1]=self.rows[0]
        with self.assertRaises(ValueError):self.verify()
    def test_no_fabricated_subject(self):
        self.x['human_participants']=1
        with self.assertRaises(ValueError):self.verify()
    def test_no_human_pass(self):
        next(r for r in self.rows if r['check_id']=='27.3')['state']='pass'
        with self.assertRaises(ValueError):self.verify()
    def test_device_claim(self):
        self.x['real_asr']=True
        with self.assertRaises(ValueError):self.verify()
    def test_identical_cards(self):
        self.c['weeks']['A']=self.c['weeks']['B']
        with self.assertRaises(ValueError):self.verify()
    def test_wrong_receipt(self):
        j=strict((P/'joint.json').read_text());j['same_key_actual_delta_minor']=2674
        with self.assertRaises(ValueError):joint(j)
    def test_cross_world_write(self):
        j=strict((P/'joint.json').read_text());j['foreign_mutation_http']=200
        with self.assertRaises(ValueError):joint(j)
    def test_remove_201_control(self):
        self.f['cases'].pop()
        with self.assertRaises(ValueError):self.verify()
if __name__=='__main__':unittest.main()
