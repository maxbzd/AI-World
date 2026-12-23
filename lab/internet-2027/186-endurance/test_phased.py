import contextlib,hashlib,inspect,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import phased as p
class Stages(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.r=Path(self.t.name);self.prog=self.r/'bin';self.prog.write_text('test');self.pack=self.r/'pack';self.pack.mkdir();self.out=self.r/'campaign'
    def fake_native(self,binary,pack,db,cmd,*args,**kw):
        # Tiny deterministic four-table database for publication faults only.
        if cmd=='new':
            with contextlib.closing(sqlite3.connect(db)) as c:
                c.executescript("""create table meta(key text primary key,value text not null);
                    create table events(seq integer primary key autoincrement,t integer,kind text,subject integer,payload text);
                    create table llm_calls(key text primary key,request text);insert into meta values ('now','0');""")
                c.execute('insert into events(t,kind,payload) values (0,?,?)',('world_created',json.dumps(dict(type='world_created',seed=12,residents=3,start=0))))
                for i in range(3):c.execute('insert into events(t,kind,subject,payload) values (0,?,?,?)',('born',i,json.dumps(dict(type='born',id=i))))
                c.commit()
        elif cmd=='run':
            with contextlib.closing(sqlite3.connect(db)) as c:
                minute=int(c.execute("select value from meta where key='now'").fetchone()[0])
                for _ in range(int(args[args.index('--days')+1])):
                    minute+=1440
                    c.execute('insert into events(t,kind,subject,payload) values (?,?,?,?)',(minute,'action_resolved',1,json.dumps(dict(type='action_resolved',id=1))))
                c.execute("update meta set value=? where key='now'",(str(minute),));c.commit()
        elif cmd=='report':
            with p.e.reader(db) as c:
                return p.e.rows_hash(c.execute('select * from events order by seq'))[:16]
        else:raise AssertionError(cmd)
        return 0.1
    def stage(self,index):
        p.phase(self.out,self.prog,self.pack,12,3,[7,7],index)
    def test_failed_publication_resumes_without_partial_target(self):
        real=p.e.backup_into
        def fail_checkpoint(src,tmp):
            # The active copy has already run. Fail while allocating backup.
            if src.name=='active.sqlite':raise InterruptedError('before backup')
            real(src,tmp)
        with patch.object(p.e,'native',side_effect=self.fake_native):
            self.stage(0)
            control=(self.out/'phase-0.sqlite').read_bytes()
            marker=(self.out/'phase-0.json').read_bytes()
            with patch.object(p.e,'backup_into',side_effect=fail_checkpoint),self.assertRaises(InterruptedError):self.stage(1)
            self.assertFalse((self.out/'phase-1.sqlite').exists())
            self.assertFalse((self.out/'phase-1.json').exists())
            self.stage(1);self.stage(2)
            self.assertTrue(p.read(self.out/'phase-2.json')['control_revalidated'])
            self.assertTrue(p.read(self.out/'phase-2.json')['equal'])
            self.assertEqual((self.out/'phase-0.sqlite').read_bytes(),control)
            self.assertEqual((self.out/'phase-0.json').read_bytes(),marker)
    def test_retry_after_checkpoint_before_marker(self):
        with patch.object(p.e,'native',side_effect=self.fake_native):
            self.stage(0)
            with patch.object(p,'save',side_effect=InterruptedError('before marker')),self.assertRaises(InterruptedError):self.stage(1)
            target=self.out/'phase-1.sqlite'
            self.assertTrue(target.is_file()); inode=target.stat().st_ino
            self.assertFalse((self.out/'phase-1.json').exists())
            self.stage(1)
            self.assertEqual(target.stat().st_ino,inode)
            self.stage(2)
            self.assertTrue(p.read(self.out/'phase-2.json')['equal'])
    def test_missing_real_continuous_control_refuses_final(self):
        with patch.object(p.e,'native',side_effect=self.fake_native):
            self.stage(0);self.stage(1)
            (self.out/'phase-0.sqlite').rename(self.out/'offsite.sqlite')
            with self.assertRaisesRegex(ValueError,'SQLite missing'):self.stage(2)
            self.assertFalse((self.out/'phase-2.json').exists())
    def test_changed_control_header_refuses_final(self):
        with patch.object(p.e,'native',side_effect=self.fake_native):
            self.stage(0);self.stage(1)
            with contextlib.closing(sqlite3.connect(self.out/'phase-0.sqlite')) as c:c.execute('PRAGMA user_version=1997')
            with self.assertRaisesRegex(ValueError,'differs from proof'):self.stage(2)
            self.assertFalse((self.out/'phase-2.json').exists())
    def test_missing_baseline_rejected(self):
        with self.assertRaisesRegex(ValueError,'begin'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],1)
        self.assertFalse(self.out.exists())
    def test_cannot_reuse_preexisting_dir(self):
        self.out.mkdir()
        with self.assertRaises(FileNotFoundError):p.phase(self.out,self.prog,self.pack,12,3,[7,7],0)
    def test_cannot_reuse_different_world(self):
        self.out.mkdir();(self.out/'configuration.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'configuration mismatch'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],0)
    def test_markers_never_replace(self):
        dst=self.r/'record';p.save(dst,{'ok':1})
        with self.assertRaises(FileExistsError):p.save(dst,{'ok':2})
        self.assertEqual(p.read(dst),{'ok':1})
    def test_same_stage_not_rerun(self):
        self.out.mkdir();cfg={'seed':12,'residents':3,'days':[7,7],'base_binary_sha256':p.e.hfile(self.prog),'pack_inputs':{}}
        p.save(self.out/'configuration.json',cfg);p.save(self.out/'phase-0.json',{'test':True})
        with self.assertRaisesRegex(ValueError,'already published'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],0)
    def test_later_phase_demands_matching_earlier_proof(self):
        self.out.mkdir();cfg={'seed':12,'residents':3,'days':[7,7],'base_binary_sha256':p.e.hfile(self.prog),'pack_inputs':{}}
        p.save(self.out/'configuration.json',cfg);p.save(self.out/'phase-0.json',{'genesis':{'test':0}})
        with patch.object(p.e,'state',return_value={'test':1}),self.assertRaisesRegex(ValueError,'differs from published proof'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],1)
if __name__=='__main__':unittest.main()
