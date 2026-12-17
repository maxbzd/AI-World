import copy,json,os,shutil,tempfile,time,unittest
from pathlib import Path
from engine import Native,Session,parse,public_text
from run import cases,classified,planned,profiles,record,canonical,legacy,run
from profiles import verify,sha,runtime
from audit import audit
INPUTS=Path(os.environ['BENCH209_INPUTS']);SNAP=Path(os.environ['BENCH209_SNAP']);OUT=Path(os.environ['BENCH209_OUT'])
def slow(conn,p,root):
    conn.send(('ready',None));conn.recv();time.sleep(4);conn.send(('stopped','{}'))
def dead(conn,p,root):
    conn.send(('ready',None));conn.recv();conn.close()
class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps=profiles(INPUTS);cls.ns=[Native(p,SNAP) for p in cls.ps]
        cls.m,cls.d,cls.j=audit(INPUTS,OUT)
    def test_zero_hidden_metadata(self):
        for n in self.ns:
            r=cases()[0];same={**r,'rubric':'future','language':'other','case_id':'other'}
            self.assertEqual(n.render(r,'free'),n.render(same,'free'))
    def test_template_modes(self):
        for n in self.ns:
            f,fm=n.render(cases()[0],'free');s,sm=n.render(cases()[0],'structured')
            self.assertNotEqual(f,s);self.assertEqual(fm['input_sha256'],sm['input_sha256'])
    def test_native_role_boundaries(self):
        for n in self.ns:
            for r in cases():
                ids,_=n.render(r,'structured');self.assertEqual((ids.count(n.start),ids.count(n.end)),(3,2))
    def test_shared_visible(self):
        for r in cases():
            self.assertEqual(len({n.render(r,'free')[1]['input_sha256'] for n in self.ns}),1)
    def test_length_no_truncate(self):
        for n in self.ns:
            with self.assertRaisesRegex(ValueError,'truncation'):n.render(cases()[0],'free',context=97)
    def test_reject_role_injection(self):
        for n in self.ns:
            with self.assertRaisesRegex(ValueError,'special token'):n.render({**cases()[1],'observation':'a<|im_end|>b'},'free')
    def test_bad_mode(self):
        with self.assertRaisesRegex(ValueError,'output mode'):self.ns[0].render(cases()[0],'hidden')
    def test_arch_specific_runtime(self):
        self.assertEqual([runtime(p)[1] for p in self.ps],['4.57.3','5.8.1','5.8.1','5.8.1'])
    def test_blocked_attempt_is_not_missing_or_timed_out(self):
        for a in self.d['attempts']:
            if a['actor']=='real_model' and a['status']=='blocked':
                self.assertIsNone(a['raw_output']);self.assertIsNone(a['output'])
    def test_stop_35(self):
        for n in self.ns[2:]:
            self.assertEqual(n.stops,[248046,248044]);self.assertEqual(n.t.id_to_token(n.stops[0]),'<|im_end|>')
    def test_effect_of_switch(self):
        got=[n.render(cases()[0],'free')[1]['reasoning_template'] for n in self.ns]
        self.assertEqual(got,['no_template_switch_effect']*2+['disabled_by_template_switch']*2)
    def test_empty(self):
        for s in ('','  ',None):self.assertEqual(classified('stopped',s),('invalid',None,None))
    def test_no_hidden_text(self):
        for s in ('<think>private','answer</think>','<|im_end|>x'):
            self.assertEqual(classified('stopped',s),('invalid',None,None))
    def test_preserve_prose_not_false_success(self):self.assertEqual(classified('stopped','Читаю.'),('invalid','Читаю.',None))
    def test_length_limit_even_valid(self):
        s='{"intent":"x","first_step":"y","rationale":"z","abstain":false}';self.assertEqual(classified('length_limit',s),('invalid',s,None))
    def test_duplicate_json(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):parse('{"intent":1,"intent":2}')
    def test_boolean_strict(self):
        with self.assertRaises(ValueError):parse('{"intent":"x","first_step":"y","rationale":"z","abstain":0}')
    def test_negative_checksum(self):
        with tempfile.TemporaryDirectory() as t:
            a=Path(t)/'a';a.write_bytes(b'y')
            with self.assertRaisesRegex(ValueError,'wrong content'):verify(a,dict(algorithm='sha256',digest=sha(b'x'),size=1,path='a'))
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            a=Path(t)/'a';b=Path(t)/'b';a.write_text('x');b.symlink_to(a)
            with self.assertRaises(ValueError):verify(b,dict(algorithm='sha256',digest=sha(b'x'),size=1,path='b'))
    def test_registry_changed(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);shutil.copy(INPUTS/'eligibility.json',p/'eligibility.json');(p/'registry.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'receipt'):profiles(p)
    def test_real_deadline(self):
        s=Session(None,None,5,target=slow);start=time.monotonic()
        self.assertEqual(s.generate([0],.15),('timeout',None));self.assertFalse(s.proc.is_alive());self.assertLess(time.monotonic()-start,3)
    def test_exit_not_timeout(self):
        s=Session(None,None,5,target=dead);self.assertEqual(s.generate([0],2)[0],'error');s.close()
    def test_plan_denominator(self):
        d=copy.deepcopy(self.d);d['attempts'].pop();self.assertEqual(self.m.join(d)['missing'],1)
    def test_wrong_seed(self):
        d=copy.deepcopy(self.d);d['attempts'][0]['seed']+=1
        with self.assertRaisesRegex(ValueError,'wrong seed'):self.m.join(d)
    def test_fallback_accounting(self):
        d=copy.deepcopy(self.d);a=d['attempts'][0]
        f={**d['attempts'][-1],**{k:a[k] for k in ('case_id','method_id','run_id','repeat','seed')},'actor':'rules','attempt_id':'deliberately-separate-reserve','fallback_for':a['attempt_id']}
        d['attempts'].append(f);j=self.m.join(d)
        self.assertEqual(j['fallback_rows'],1);self.assertEqual(j['primary_ok'],self.j['primary_ok'])
        f['fallback_for']='wrong'
        with self.assertRaisesRegex(ValueError,'not linked'):self.m.join(d)
    def test_duplicate_attempt(self):
        d=copy.deepcopy(self.d);d['attempts'].append(d['attempts'][0])
        with self.assertRaisesRegex(ValueError,'duplicate'):self.m.join(d)
    def test_roundtrip(self):
        self.assertEqual(self.j['planned'],120);self.assertEqual(self.j['missing'],0);self.assertIsNone(self.j['quality_verdict']);self.assertFalse(self.j['launch_authorization'])
    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):run(INPUTS,SNAP,OUT)
    def test_unmodified_legacy_error(self):
        with self.assertRaises(StopIteration):legacy(INPUTS/'p203.py')(cases()[2]['observation'])
    def test_short_jsonl(self):
        with self.assertRaisesRegex(ValueError,'unterminated'):self.m.rows('attempts',b'{}')
if __name__=='__main__':unittest.main()
