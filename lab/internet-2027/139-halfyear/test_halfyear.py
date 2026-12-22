"""Synthetic unit fixtures for the *measurer*; never treated as a real world run."""
import contextlib, copy, hashlib, json, sqlite3, tempfile, unittest
from pathlib import Path
from halfyear import END, Invalid, fork_copy, scan, settled
from summarize import check_pair, summarize
from compare import contrast

def fake_pair(i=1):
    h=lambda s:hashlib.sha256(s.encode()).hexdigest()
    n=500 if i==12 else 8
    a=dict(now=END,events=n+5,pack_hash=111,journal=h(str(i)+"end"),native_state="d"*16,
           metrics=dict(resolved=2,refused=1,optional_actions=1,optional_minutes=5,scheduled_after_endpoint=0),
           witnesses=dict(optional=[n+2,8,1,0,"walk",5],refused=[n+4,120,2,0,"buy"]),ordinary_examples={},
           run_ms=5,save_bytes=4096,reopen_ms=1)
    return dict(scope="native-identical-control",halfyear_accepted=False,seed=139000+i,residents=n,
        binary_sha256=[h("binary")]*2,same_history=True,initial_journal=h(str(i)+"start"),
        sides=[a,copy.deepcopy(a)],mutation=dict(altered_seq=n+1,detected=True,journal=h("mut")) if i==1 else None)

class Summary(unittest.TestCase):
    def test_empty(self):
        with self.assertRaises(Invalid):summarize([])
    def test_complete_not_accepted(self):
        r=summarize([fake_pair(i) for i in range(1,13)])
        self.assertTrue(r["complete_control_group"]);self.assertFalse(r["halfyear_accepted"])
    def test_partial_no_500(self):
        r=summarize([fake_pair()]);self.assertIn(12,r["missing"]);self.assertFalse(r["includes_500"])
    def test_duplicate(self):
        with self.assertRaises(Invalid):summarize([fake_pair(),fake_pair()])
    def test_copied_pair_for_another_seed(self):
        a=fake_pair();b=copy.deepcopy(a);b['seed']=139002
        with self.assertRaises(Invalid):summarize([a,b])
    def test_changed_same_counts(self):
        r=fake_pair();r["sides"][1]["journal"]="f"*64
        with self.assertRaises(Invalid):check_pair(r,1)
    def test_inert_negative(self):
        r=fake_pair();r["mutation"]["journal"]=r["sides"][0]["journal"]
        with self.assertRaises(Invalid):check_pair(r,1)
    def test_wrong_seed_population_clock_binary(self):
        for change in [lambda r:r.update(residents=500),lambda r:r.update(seed=139002),
                lambda r:r["sides"][1].update(now=END-1),lambda r:r["binary_sha256"].__setitem__(0,"a"*64)]:
            r=fake_pair();change(r)
            with self.assertRaises(Invalid):check_pair(r,1)
    def test_bogus_counts_witness(self):
        for change in [lambda a:a["metrics"].update(optional_actions=3),lambda a:a["witnesses"]["optional"].__setitem__(1,END+1)]:
            r=fake_pair();change(r["sides"][0])
            with self.assertRaises(Invalid):check_pair(r,1)
    def test_world_material_only_once(self):
        r=summarize([fake_pair()]);self.assertEqual((r["refusals_single_side"],r["optional_minutes_single_side"]),(1,5))

class Contrast(unittest.TestCase):
    def make(self):
        origin=fake_pair();ab=copy.deepcopy(origin)
        ab.update(scope="native-contrast",binary_sha256=[origin["binary_sha256"][0],"f"*64])
        return origin,ab
    def test_matching_source(self):
        c,ab=self.make();r=contrast([c],[ab]);self.assertEqual(r["changed_pair_count"],0);self.assertFalse(r["halfyear_accepted"])
    def test_false_equivalence(self):
        c,ab=self.make();ab["sides"][1]["journal"]="b"*64
        with self.assertRaises(Invalid):contrast([c],[ab])
    def test_disagreement_remains_visible(self):
        c,ab=self.make();ab["sides"][1]["journal"]="b"*64;ab["same_history"]=False
        self.assertEqual(contrast([c],[ab])["changed_pair_count"],1)
    def test_wrong_reference(self):
        c,ab=self.make();ab["initial_journal"]="b"*64
        with self.assertRaises(Invalid):contrast([c],[ab])

class Journal(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/"world.db"
        self.c=sqlite3.connect(self.db);self.addCleanup(self.c.close)
        self.c.executescript("create table meta(key text,value text);insert into meta values('now','100');create table events(seq integer primary key,t int,kind text,subject int,payload text);")
        self.add(0,"world_created",None,seed=10,residents=1,pack="kyiv-2019",start=0,pack_hash=111)
        self.add(0,"born",1,id=1)
        self.action(22,True,"walk");self.action(30,False,"walk");self.action(45,True,"course")
    def add(self,t,kind,subject,**data):
        self.c.execute("insert into events(t,kind,subject,payload) values(?,?,?,?)",(t,kind,subject,json.dumps(dict(type=kind,**data))))
        self.c.commit()
    def action(self,t,ok,k):self.add(t,"action_resolved",1,id=1,actions=[dict(ok=ok,minutes=15,primitive=dict(kind="leisure",activity=k))])
    def read(self):return scan(self.db,10,1,100)
    def test_discretionary_not_work(self):
        m=self.read()["metrics"];self.assertEqual((m["optional_actions"],m["optional_minutes"],m["refused"]),(1,15,1))
    def test_scheduled_not_yet_happened(self):
        self.action(110,True,"games");m=self.read()["metrics"]
        self.assertEqual((m["scheduled_after_endpoint"],m["resolved"],m["optional_minutes"]),(1,3,15))
    def test_wrong_future_actor(self):
        self.action(110,True,"games");self.c.execute("update events set subject=2 where seq=6");self.c.commit()
        with self.assertRaises(Invalid):self.read()
    def test_wrong_future_kind(self):
        self.add(101,"payday",1,id=1,amount_minor=5)
        with self.assertRaises(Invalid):self.read()
    def test_foreign_actor(self):
        self.c.execute("update events set subject=2 where seq=3");self.c.commit()
        with self.assertRaises(Invalid):self.read()
    def test_missing_header_and_gap(self):
        self.c.execute("delete from events where seq=1");self.c.commit()
        with self.assertRaises(Invalid):self.read()
    def test_declared_clock_seed(self):
        for args in [(10,1,101),(11,1,100),(10,2,100)]:
            with self.assertRaises(Invalid):scan(self.db,*args)
    def test_wal_is_empty_vs_outstanding(self):
        path=Path(self.tmp.name)/"fresh.db";path.write_bytes(b"db")
        wal=Path(str(path)+"-wal");wal.touch();self.assertTrue(settled(path));fork_copy(path,Path(self.tmp.name)/"copy")
        wal.write_bytes(b"pending")
        with self.assertRaises(Invalid):fork_copy(path,Path(self.tmp.name)/"discard")

if __name__=="__main__":unittest.main()
