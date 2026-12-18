import copy, json, sqlite3, tempfile, unittest
from pathlib import Path
from controls import classify,concurrent_seat,editorial,seats,three_editions
from native import adapt, test_names
from report import account,newspaper,links,generate,loadjson,HERE
from world import World,rows
class Bench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs=loadjson(HERE/"inputs.json"); cls.atlas=(HERE.parents[2]/"docs/mind-benchmark/ATLAS.md").read_text()
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.path=Path(t.name)
    def test_zero_receipt_before_post_and_after_revocation(self):
        w=World(self.path/"a","A");self.addCleanup(w.close)
        self.assertIsNone(w.read("a",4,("A",1)));self.assertEqual([],w.events())
        w.append("p","post",id=1,author=1,private=True,text="grant member 4",origin=None)
        w.append("m","member",who=4,allowed=True);w.read("r",4,("A",1));w.append("n","member",who=4,allowed=False)
        before=w.events();self.assertIsNone(w.read("retry",4,("A",1)));self.assertEqual(before,w.events())
    def test_detached_parent_and_reused_id_fail_atomically(self):
        w=World(self.path/"a","A");self.addCleanup(w.close)
        post=lambda rid,id,src:w.append(rid,"post",id=id,author=1,private=False,text="x",origin=src)
        post("p",1,None);post("p2",2,1);w.append("del","delete",id=1)
        saved=w.events()
        for rid,id,src in [("bad",1,None),("bad2",3,1),("bad3",3,3)]:
            with self.assertRaises(ValueError):post(rid,id,src)
            self.assertEqual(saved,w.events())
        self.assertIsNone(w.view(4,("A",2)))
    def test_old_sequence_cannot_restore_rights(self):
        w=World(self.path/"a","A");self.addCleanup(w.close)
        w.append("m","member",who=2,allowed=True); p=w.append("p","post",id=1,author=1,private=True,text="x",origin=None)
        self.assertIsNotNone(w.view(2,("A",1),at=p))
        w.read("r",2,("A",1)); w.append("n","member",who=2,allowed=False)
        self.assertIsNone(w.view(2,("A",1),"archive",p));self.assertIn((2,1),w.project()[3])
        with self.assertRaises(ValueError):w.append("bad","member",who=2,allowed="no")
        self.assertIsNone(w.view(2,["A"]))
    def test_retry_conflict(self):
        w=World(self.path/"a","A");self.addCleanup(w.close)
        r=w.append("p","member",who=1,allowed=True);self.assertEqual(r,w.append("p","member",who=1,allowed=True))
        with self.assertRaises(ValueError):w.append("p","member",who=2,allowed=True)
        self.assertEqual(1,len(w.events()))
    def test_fixture_isolation_and_private_retention(self):
        v=rows(self.path); self.assertEqual(v["protected_after_reopen"],[None]*6)
        self.assertEqual(v["new_private_after_revocation"],[None]*6);self.assertIsNone(v["after_world_switch"])
        self.assertIsNone(v["role_after_text"]);self.assertIsNone(v["namesake_after_move"])
        self.assertEqual(v["transfers"],[[21,1,{"alias":"A"}]]);self.assertEqual(v["obligations_at_origin"],[[11,1,"ticket-1"]])
        self.assertTrue(v["before_deletion"]);self.assertIsNone(v["after_deletion"])
        with self.assertRaises(ValueError):rows(self.path)
    def test_seat_conflict_and_in_person_waitlist(self):
        x=seats(self.path);self.assertEqual(x["reopened_rows"],4);self.assertEqual(x["journal"][-1][-2:],["walk","waitlist"])
        y=concurrent_seat(self.path);self.assertEqual([y[k] for k in ("accepted","declined","retry_inserts","persisted")],[1,1,0,1])
    def test_account_bad_union(self):
        a=copy.deepcopy(self.inputs["recorded_account"]); a["audience"]["unique_known"]=7
        with self.assertRaisesRegex(ValueError,"union"):account(a)
    def test_fabricated_external_intersection(self):
        a=copy.deepcopy(self.inputs["recorded_account"]);a["audience"]["unique_total"]=7
        with self.assertRaises(ValueError):account(a)
    def test_unjustified_receipt_and_role(self):
        a=copy.deepcopy(self.inputs["recorded_account"]);a["after_revocation"]["link"]={"id":102}
        with self.assertRaises(ValueError):account(a)
        a=copy.deepcopy(self.inputs["recorded_account"]);a["public"]["posts"]=a["approved"]["posts"]
        with self.assertRaises(ValueError):account(a)
    def test_news_parent_receipt_and_witness(self):
        for mutate in (lambda t:t["public_chain"][2].update(root=99),lambda t:t["receipt_15"].update(event_refs=[]),lambda t:t["unread_16"].update(source_refs=[99]),lambda t:t["without_delivery_15"].update(followed=None)):
            t=copy.deepcopy(self.inputs["recorded_news"]);mutate(t)
            with self.assertRaises(ValueError):newspaper(t)
    def test_three_reprints_control(self):
        x=three_editions();self.assertEqual(3,sum(e[1]=="reprint" for e in x["journal"]))
        self.assertEqual(x["observed"]["15"]["receipt_refs"],[6,8]);self.assertEqual(x["without_delivery_15"]["receipt_refs"],[6])
    def test_proxy_not_a_popularity_contest(self):
        x=editorial();self.assertNotEqual(x["selection_by_consequence"],x["selection_by_reactions"])
        self.assertNotIn("tomorrow",x["available"]);self.assertNotIn("secret",x["available"])
        d=[[1,"a","read",3],[2,"a","read",3]];self.assertEqual(1,classify(d,2)["a"]["readers"])
        with self.assertRaises(ValueError):classify(d[::-1],2)
    def test_annual_denominator_not_silently_reduced(self):
        self.assertEqual([20,36],list(map(len,links(self.atlas))))
        with self.assertRaises(ValueError):links(self.atlas.replace("| 17.1 |","| xx |"))
    def test_log_parser_no_blank_success(self):
        for s in ("","test result: ok. 0 passed","test a ... ok","test a ... ok\ntest x ... FAILED","test a ... ok\ntest a ... ok"):
            with self.assertRaises(ValueError):test_names(s)
    def test_unexpected_example_not_adapted(self):
        with self.assertRaises(ValueError):adapt("for actor in 2..=11 {}")
    def test_json_duplicate_and_absent_module(self):
        p=self.path/"bad";p.write_text('{"id":1,"id":2}')
        with self.assertRaises(ValueError):loadjson(p)
        x=copy.deepcopy(self.inputs);x["boundaries"]=[]
        with self.assertRaises(ValueError):generate(x,self.atlas,self.path)
    def test_independent_regeneration(self):
        a=self.path/"a"; b=self.path/"b";a.mkdir();b.mkdir();out=generate(self.inputs,self.atlas,a)
        self.assertEqual(out,generate(self.inputs,self.atlas,b))
        emitted=[json.loads(v) for v in out["coverage.jsonl"].splitlines()]
        self.assertEqual(20,len({x["check_id"] for x in emitted}))
        self.assertTrue(all(not x["evidence_ref"] for x in emitted if x["state"]=="unrun"))
if __name__=="__main__":unittest.main()
