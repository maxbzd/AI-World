import copy,json,subprocess,sys,unittest
from handover import HERE,BASE,LEDGER,validate,lines
from freeze import freeze
class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.doc=json.loads((HERE/'readiness.json').read_text())
    def change(self,fn):
        d=copy.deepcopy(self.doc);fn(d)
        with self.assertRaises((ValueError,KeyError,TypeError)):validate(d)
    def test_complete(self):self.assertEqual(list(range(92,192)),[r['id'] for r in validate(self.doc)])
    def test_scope(self):self.change(lambda d:d.update(integrated=True))
    def test_drop(self):self.change(lambda d:d['rows'].pop(10))
    def test_duplicate(self):self.change(lambda d:d['rows'].__setitem__(12,d['rows'][11]))
    def test_no_pin(self):self.change(lambda d:d['rows'][4].update(sha='main'))
    def test_foreign_task(self):self.change(lambda d:d['rows'][0].update(spec='01/93.md'))
    def test_missing_control(self):self.change(lambda d:d['rows'][0].update(checks='—'))
    def test_duplicate_pr(self):self.change(lambda d:d['rows'][5].update(pr=d['rows'][4]['pr']))
    def test_no_release(self):self.change(lambda d:d['rows'][-1].update(status='Изолированно проверено'))
    def test_blank_limits(self):self.change(lambda d:d['rows'][2].update(limits=' '))
    def test_foreign_source(self):self.change(lambda d:d.update(ledger='f'*40))
    def test_wrong_valid_sha(self):self.change(lambda d:d['rows'][0].update(sha=d['rows'][1]['sha']))
    def test_status_fiction(self):self.change(lambda d:d['rows'][0].update(status='Готов в общей игре'))
    def test_mismatched_claim(self):self.change(lambda d:d['rows'][1].update(checks=d['rows'][2]['checks']))
    def test_render(self):self.assertEqual((HERE/'MAP.md').read_text(),'\n'.join(lines(self.doc))+'\n')
    def cli(self,*args):
        return subprocess.run([sys.executable,'-B',str(HERE/'handover.py'),*args],capture_output=True,text=True,cwd=HERE)
    def test_documented_queries(self):
        for query in ('164','клуб','КЛУБЫ','СКРЫТЫЕ','№164','№ 164','  № 164  '):
            with self.subTest(query=query):
                r=self.cli(query)
                self.assertEqual(r.returncode,0,r.stderr)
                self.assertIn('№164:',r.stdout)
                self.assertEqual(r.stdout.count('№164:'),1)
                self.assertNotIn('Traceback',r.stderr)
    def test_empty_and_unknown_queries(self):
        for q in ('',' ','№','№  ','неттакогозадания','999'):
            with self.subTest(query=q):
                r=self.cli(q)
                self.assertNotEqual(r.returncode,0)
                self.assertEqual(r.stdout,'')
                self.assertNotIn('Traceback',r.stderr)
    def test_documented_map_commands(self):
        r=self.cli('--verify')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('100 unique tasks',r.stdout)
        r=self.cli('--map')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(r.stdout,(HERE/'MAP.md').read_text())
if __name__=='__main__':unittest.main()
