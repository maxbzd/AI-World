"""Contract fixtures: not live acceptance. All data fictional and abbreviated."""
import json,re,sqlite3,tempfile,unittest
from contextlib import closing
from unittest.mock import patch
from pathlib import Path
from productcheck import audit, Invalid, activity_windows

class Checks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.db=Path(self.temp.name)/"w.db"
        with sqlite3.connect(self.db) as c:
            c.executescript("CREATE TABLE meta(key PRIMARY KEY,value);INSERT INTO meta VALUES('now','3100');"
                "CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT,t,kind,subject,payload);"
                "CREATE TABLE founding_150_data(seq INTEGER PRIMARY KEY,request,product,op);")
        self.ev(1,0,{"type":"world_created","seed":9,"residents":4,"pack_hash":123,"start":0},None)

        for who in range(1,5):
            self.sql("INSERT INTO events VALUES(?,?,?,?,?)",(who+1,0,"born",who,json.dumps({"type":"born","id":who})))

    # Four real birth rows precede the logical fixture stream. Helpers keep the short
    # timeline labels used by individual tests readable.
    @staticmethod
    def seq(n):return n+4 if n>1 else n

    def sql(self,query,args=()):
        query=re.sub(r"WHERE seq=(\d+)",lambda m:"WHERE seq="+str(self.seq(int(m[1]))),query)
        with closing(sqlite3.connect(self.db)) as c:c.execute(query,args);c.commit()

    def ev(self,s,t,e,actor):
        self.sql("INSERT INTO events VALUES(?,?,?,?,?)",(self.seq(s),t,e["type"],actor,json.dumps(e)))

    def origin(self,seq=2,who=1):
        self.term(seq,0,who,0,"start",form="solo",service="count",price_minor=7,title="same")

    def term(self,s,t,who,p,k,**op):
        fx=[[who,{"type":"stat","stat":"energy","d":-{"start":15,"work":30,"ready":10}.get(k,2)/10}]]
        if k=="work":fx.append([who,{"type":"cash","amount":-75}])
        if k=="buy":fx.extend([[who,{"type":"cash","amount":-7}],[1,{"type":"cash","amount":7}]])
        self.ev(s,t,{"type":"effects","id":who,"cause":"founding_agreement_150_v1","effects":fx},who)
        self.sql("INSERT INTO founding_150_data VALUES(?,?,?,?)",(self.seq(s),f"r:{s}",self.seq(p),json.dumps(dict(kind=k,**op))))

    def store(self,seq,day,k,who=2,version=1):
        q={"product":{"owner":1,"work":6},"actor":who,"now":day*1440,"intent":{"kind":k,"version":version},
           "request_id":f"s-{seq}","revision":self.seq(seq)-1,"approved_minor":0}
        self.ev(seq,day*1440,{"type":"appstores_v1","record":{"request":q,"paid_minor":0}},None)

    def reducer_only(self):
        # Unit checks of aggregation on illustrative events. Never used by a real-save test.
        # The separate editions.py and receipt_failures.py exercise the nonmocked native verifier.
        with patch("productcheck.verify_stores") as verification:
            result=self.fixture_audit()
            verification.assert_called_once()
            return result

    def fixture_audit(self):
        # Synthetic reducer assertions only. No skip/test flag in the public API.
        with patch("productcheck.verify_founding", return_value=None):
            return audit(self.db)

    def test_founding_needs_pinned_full_native_replay(self):
        self.ready()
        with self.assertRaisesRegex(Invalid,"require --game-bin"):audit(self.db)

    def test_wrong_founding_binary_is_not_executed(self):
        self.ready()
        path=Path(self.temp.name)/"aiworld";path.write_bytes(b"not-the-tested-native-binary")
        with patch("productcheck.subprocess.run") as run:
            with self.assertRaisesRegex(Invalid,"SHA-256"):audit(self.db,game_bin=path)
            run.assert_not_called()

    def ready(self):
        self.origin()
        for s in [3,4,5]:self.term(s,1,1,2,"work")
        self.term(6,1,1,2,"ready")

    def test_empty_has_unknown_not_zero(self):
        r=self.fixture_audit();self.assertEqual(r["projects"],[]);self.assertIsNone(r["founding_uses"])
    def test_two_same_names_not_same_project(self):
        self.origin();self.origin(3,2);self.assertEqual([p["id"] for p in self.fixture_audit()["projects"]],[6,7])
    def test_original_provenance_cannot_be_asserted_by_request_id(self):
        self.origin();self.sql("UPDATE founding_150_data SET request='policy150:0'")
        self.assertNotIn("autonomous",self.fixture_audit()["projects"][0])
    def test_pre_release_failure_not_release(self):
        self.origin();self.term(3,1,1,2,"close");r=self.fixture_audit();self.assertEqual(r["closed_before_ready"],1)
        self.assertIsNone(r["projects"][0]["ready_seq"])
    def test_receipt_deleted(self):
        self.origin();self.sql("DELETE FROM founding_150_data");self.assertRaises(Invalid,self.fixture_audit)
    def test_orphan_receipt(self):
        self.origin();self.sql("DELETE FROM events WHERE seq=2");self.assertRaises(Invalid,self.fixture_audit)
    def test_empty_cost_start_not_a_real_start(self):
        self.origin();self.sql("UPDATE events SET payload=json_set(payload,'$.effects',json('[]')) WHERE seq=2")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_impossible_terms(self):
        self.origin();self.sql("UPDATE founding_150_data SET op=json_set(op,'$.price_minor',-7)")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_unrelated_resident_cannot_mark_ready(self):
        self.origin()
        for seq in [3,4,5]:self.term(seq,1,1,2,"work")
        self.term(6,1,3,2,"ready")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_wrong_creditor_cannot_receive_sale(self):
        self.ready();self.term(7,6,2,2,"buy")
        self.sql("UPDATE events SET payload=json_set(payload,'$.effects[2][0]',3) WHERE seq=7")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_phantom_repeat_is_not_a_receipt(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"open_web",who=777777);self.store(4,1,"open_web",who=777777)
        self.assertRaises(Invalid,self.fixture_audit)
    def test_without_native_store_real_residents_not_enough(self):
        self.store(2,0,"open_shop",1);self.store(3,1,"open_web");self.store(4,2,"open_web")
        with self.assertRaisesRegex(Invalid,"require --store-bin"):self.fixture_audit()
    def test_unsealed_even_if_provided_native_tool(self):
        self.store(2,0,"open_shop",1)
        # Native executable is never launched: evidence must have a seal before invocation.
        import shutil
        with tempfile.TemporaryDirectory() as t:
            binary=Path(t)/"aiworld-appstores";binary.touch()
            with self.assertRaisesRegex(Invalid,"missing native storefront receipt seal"):
                audit(self.db,store_bin=binary)
    def test_cooperative_exact_splits_handover_and_exit(self):
        self.term(2,0,1,0,"start",form="cooperative",service="count",price_minor=7)
        self.term(3,1,1,2,"invite",resident=2,bps=3333,duty="build")
        self.term(4,1,2,2,"accept");self.term(5,1,1,2,"work");self.term(6,1,1,2,"work");self.term(7,1,2,2,"work")
        self.term(8,1,1,2,"nominate",resident=2);self.term(9,1,2,2,"take_lead");self.term(10,1,2,2,"ready")
        self.term(11,1,3,2,"buy")
        # Floors: 6667 -> 4; 3333 -> 2, plus rounding unit to the new lead (not founder).
        self.sql("UPDATE events SET payload=json_set(payload,'$.effects[2][1].amount',4,'$.effects[#]',json(?)) WHERE seq=11",
                 (json.dumps([2,{"type":"cash","amount":3}]),))
        self.assertEqual(self.fixture_audit()["projects"][0]["buyers"],[3])
        self.term(12,1,1,2,"leave");self.term(13,1,4,2,"buy")
        with self.assertRaisesRegex(Invalid,"entitled recipients"):self.fixture_audit()
        self.sql("UPDATE events SET payload=json_set(payload,'$.effects[2][0]',2) WHERE seq=13")
        self.assertEqual(self.fixture_audit()["projects"][0]["buyers"],[3,4])
    def test_unaccepted_nomination_does_not_grant_control(self):
        self.origin()
        self.term(3,1,2,2,"take_lead")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_wrong_actor(self):
        self.origin();self.sql("UPDATE events SET subject=2 WHERE seq=2");self.assertRaises(Invalid,self.fixture_audit)
    def test_double_request(self):
        self.origin();self.origin(3,2);self.sql("UPDATE founding_150_data SET request='x'");self.assertRaises(Invalid,self.fixture_audit)
    def test_without_labor(self):
        self.origin();self.term(3,1,1,2,"ready");self.assertRaises(Invalid,self.fixture_audit)
    def test_wrong_work_payment(self):
        self.ready();self.sql("UPDATE events SET payload=replace(payload,'-75','-74') WHERE seq=3")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_buy_not_visit_or_use(self):
        self.ready();self.term(7,6,2,2,"buy");r=self.fixture_audit()
        self.assertEqual(r["projects"][0]["buyers"],[2]);self.assertIsNone(r["founding_uses"])
    def test_cross_world_pasted_receipt(self):
        self.origin();self.sql("UPDATE founding_150_data SET seq=100");self.assertRaises(Invalid,self.fixture_audit)
    def test_bad_store_version(self):
        self.store(2,0,"open_shop",1);self.store(3,1,"recall",1);self.assertRaises(Invalid,self.fixture_audit)
    def test_duplicate_release(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"release",1);self.store(4,0,"release",1)
        self.assertRaises(Invalid,self.fixture_audit)
    def test_recall_keeps_history(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"release",1);self.store(4,1,"recall",1)
        self.assertEqual(self.reducer_only()["storefronts"][0]["editions"],[[7,"release",1],[8,"recall",1]])
    def test_install_or_owner_not_visitor(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"install");self.store(4,1,"open_web",1)
        self.assertEqual(self.reducer_only()["storefronts"][0]["unique"],0)
    def test_repeat_not_same_day_or_two_people(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"open_web");self.store(4,0,"open_web");self.store(5,1,"open_web",3)
        self.assertEqual(self.reducer_only()["storefronts"][0]["repeat_different_days"],0)
        self.store(6,2,"open_web");self.assertEqual(self.reducer_only()["storefronts"][0]["repeat_different_days"],1)
    def test_monopoly_without_denominator_unknown(self):
        self.assertIsNone(activity_windows({},0,100000)["all_tracked_activity_on_one_product_twice"])
    def test_short_window_is_not_persistence(self):
        self.store(2,0,"open_shop",1);self.store(3,1,"open_web")
        self.assertIsNone(self.reducer_only()["market_activity"]["all_tracked_activity_on_one_product_twice"])
    def test_two_windows_with_switch_not_monopoly(self):
        d={(1,1):{"visits":[[2,50,2]]},(3,9):{"visits":[[3,43201,2]]}}
        r=activity_windows(d,0,86400);self.assertFalse(r["all_tracked_activity_on_one_product_twice"])
        d[(1,1)]["visits"].extend(d.pop((3,9))["visits"])
        self.assertTrue(activity_windows(d,0,86400)["all_tracked_activity_on_one_product_twice"])
    def test_multiple_homing_distinct_people_vs_pairs(self):
        d={(1,1):{"visits":[[2,32,2],[3,38,2]]},(3,9):{"visits":[[4,37,2]]}}
        r=activity_windows(d,0,86400)["windows"][0]
        self.assertEqual((r["active_people"],r["active_app_people_pairs"],r["largest_share"]),(1,2,[1,2]))
    def test_overlapping_store_and_founding_keys_not_joined(self):
        self.origin();self.store(3,0,"open_shop",1);self.store(4,1,"open_web");self.store(5,2,"open_web")
        r=self.reducer_only();self.assertEqual(r["storefronts"][0]["repeat_different_days"],1)
        self.assertIsNone(r["native_links_founding_to_store"]);self.assertIsNone(r["founding_uses"])
    def test_two_roots(self):
        self.ev(2,1,{"type":"world_created"},None);self.assertRaises(Invalid,self.fixture_audit)
    def test_deleted_tail(self):
        self.origin();self.sql("DELETE FROM founding_150_data");self.sql("DELETE FROM events WHERE seq=2")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_gap_below_watermark(self):
        self.origin();self.origin(3,2);self.sql("DELETE FROM founding_150_data WHERE seq=2")
        self.sql("DELETE FROM events WHERE seq=2");self.assertRaises(Invalid,self.fixture_audit)
    def test_not_a_save(self):
        self.sql("DROP TABLE events");self.assertRaises(Invalid,self.fixture_audit)
    def test_ambiguous_json(self):
        self.origin();self.sql("UPDATE founding_150_data SET op='{\"kind\":\"start\",\"kind\":\"ready\"}'")
        self.assertRaises(Invalid,self.fixture_audit)
    def test_observer_read_only(self):
        self.ready();before=self.db.read_bytes();self.assertEqual(self.fixture_audit(),self.fixture_audit());self.assertEqual(before,self.db.read_bytes())
    def test_open_transaction_is_not_a_sealed_copy(self):
        Path(str(self.db)+"-wal").write_bytes(b"x");self.assertRaises(Invalid,self.fixture_audit)
    def test_mismatched_header(self):
        self.store(2,0,"open_shop",1);self.sql("UPDATE events SET kind='god' WHERE seq=2")
        self.assertRaises(Invalid,self.fixture_audit)

if __name__=="__main__":unittest.main()
