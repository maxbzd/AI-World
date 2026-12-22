"""Contract fixtures: not live acceptance. All data fictional and abbreviated."""
import copy,json,sqlite3,tempfile,unittest
from contextlib import closing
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
        self.ev(1,0,{"type":"world_created","seed":9,"residents":3,"pack_hash":123,"start":0},None)

    def sql(self,query,args=()):
        with closing(sqlite3.connect(self.db)) as c:c.execute(query,args);c.commit()

    def ev(self,s,t,e,actor):
        self.sql("INSERT INTO events VALUES(?,?,?,?,?)",(s,t,e["type"],actor,json.dumps(e)))

    def origin(self,seq=2,who=1):
        self.term(seq,0,who,0,"start",service="count",price_minor=7,title="same")

    def term(self,s,t,who,p,k,**op):
        fx=[[who,{"type":"stat","stat":"energy","d":-{"start":15,"work":30,"ready":10}.get(k,2)/10}]]
        if k=="work":fx.append([who,{"type":"cash","amount":-75}])
        if k=="buy":fx.extend([[who,{"type":"cash","amount":-7}],[1,{"type":"cash","amount":7}]])
        self.ev(s,t,{"type":"effects","id":who,"cause":"founding_agreement_150_v1","effects":fx},who)
        self.sql("INSERT INTO founding_150_data VALUES(?,?,?,?)",(s,f"r:{s}",p,json.dumps(dict(kind=k,**op))))

    def store(self,seq,day,k,who=2,version=1):
        q={"product":{"owner":1,"work":2},"actor":who,"now":day*1440,"intent":{"kind":k,"version":version}}
        self.ev(seq,day*1440,{"type":"appstores_v1","record":{"request":q,"paid_minor":0}},None)

    def ready(self):
        self.origin()
        for s in [3,4,5]:self.term(s,1,1,2,"work")
        self.term(6,1,1,2,"ready")

    def test_empty_has_unknown_not_zero(self):
        r=audit(self.db);self.assertEqual(r["projects"],[]);self.assertIsNone(r["founding_uses"])
    def test_two_same_names_not_same_project(self):
        self.origin();self.origin(3,2);self.assertEqual([p["id"] for p in audit(self.db)["projects"]],[2,3])
    def test_original_provenance_cannot_be_asserted_by_request_id(self):
        self.origin();self.sql("UPDATE founding_150_data SET request='policy150:0'")
        self.assertNotIn("autonomous",audit(self.db)["projects"][0])
    def test_pre_release_failure_not_release(self):
        self.origin();self.term(3,1,1,2,"close");r=audit(self.db);self.assertEqual(r["closed_before_ready"],1)
        self.assertIsNone(r["projects"][0]["ready_seq"])
    def test_receipt_deleted(self):
        self.origin();self.sql("DELETE FROM founding_150_data");self.assertRaises(Invalid,audit,self.db)
    def test_orphan_receipt(self):
        self.origin();self.sql("DELETE FROM events WHERE seq=2");self.assertRaises(Invalid,audit,self.db)
    def test_empty_cost_start_not_a_real_start(self):
        self.origin();self.sql("UPDATE events SET payload=json_set(payload,'$.effects',json('[]')) WHERE seq=2")
        self.assertRaises(Invalid,audit,self.db)
    def test_impossible_terms(self):
        self.origin();self.sql("UPDATE founding_150_data SET op=json_set(op,'$.price_minor',-7)")
        self.assertRaises(Invalid,audit,self.db)
    def test_wrong_actor(self):
        self.origin();self.sql("UPDATE events SET subject=2 WHERE seq=2");self.assertRaises(Invalid,audit,self.db)
    def test_double_request(self):
        self.origin();self.origin(3,2);self.sql("UPDATE founding_150_data SET request='x'");self.assertRaises(Invalid,audit,self.db)
    def test_without_labor(self):
        self.origin();self.term(3,1,1,2,"ready");self.assertRaises(Invalid,audit,self.db)
    def test_wrong_work_payment(self):
        self.ready();self.sql("UPDATE events SET payload=replace(payload,'-75','-74') WHERE seq=3")
        self.assertRaises(Invalid,audit,self.db)
    def test_buy_not_visit_or_use(self):
        self.ready();self.term(7,6,2,2,"buy");r=audit(self.db)
        self.assertEqual(r["projects"][0]["buyers"],[2]);self.assertIsNone(r["founding_uses"])
    def test_cross_world_pasted_receipt(self):
        self.origin();self.sql("UPDATE founding_150_data SET seq=100");self.assertRaises(Invalid,audit,self.db)
    def test_bad_store_version(self):
        self.store(2,0,"open_shop",1);self.store(3,1,"recall",1);self.assertRaises(Invalid,audit,self.db)
    def test_duplicate_release(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"release",1);self.store(4,0,"release",1)
        self.assertRaises(Invalid,audit,self.db)
    def test_recall_keeps_history(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"release",1);self.store(4,1,"recall",1)
        self.assertEqual(audit(self.db)["storefronts"][0]["editions"],[[3,"release",1],[4,"recall",1]])
    def test_install_or_owner_not_visitor(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"install");self.store(4,1,"open_web",1)
        self.assertEqual(audit(self.db)["storefronts"][0]["unique"],0)
    def test_repeat_not_same_day_or_two_people(self):
        self.store(2,0,"open_shop",1);self.store(3,0,"open_web");self.store(4,0,"open_web");self.store(5,1,"open_web",3)
        self.assertEqual(audit(self.db)["storefronts"][0]["repeat_different_days"],0)
        self.store(6,2,"open_web");self.assertEqual(audit(self.db)["storefronts"][0]["repeat_different_days"],1)
    def test_monopoly_without_denominator_unknown(self):
        self.assertIsNone(activity_windows({},0,100000)["all_tracked_activity_on_one_product_twice"])
    def test_short_window_is_not_persistence(self):
        self.store(2,0,"open_shop",1);self.store(3,1,"open_web")
        self.assertIsNone(audit(self.db)["market_activity"]["all_tracked_activity_on_one_product_twice"])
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
        r=audit(self.db);self.assertEqual(r["storefronts"][0]["repeat_different_days"],1)
        self.assertIsNone(r["native_links_founding_to_store"]);self.assertIsNone(r["founding_uses"])
    def test_two_roots(self):
        self.ev(2,1,{"type":"world_created"},None);self.assertRaises(Invalid,audit,self.db)
    def test_deleted_tail(self):
        self.origin();self.sql("DELETE FROM founding_150_data");self.sql("DELETE FROM events WHERE seq=2")
        self.assertRaises(Invalid,audit,self.db)
    def test_gap_below_watermark(self):
        self.origin();self.origin(3,2);self.sql("DELETE FROM founding_150_data WHERE seq=2")
        self.sql("DELETE FROM events WHERE seq=2");self.assertRaises(Invalid,audit,self.db)
    def test_not_a_save(self):
        self.sql("DROP TABLE events");self.assertRaises(Invalid,audit,self.db)
    def test_ambiguous_json(self):
        self.origin();self.sql("UPDATE founding_150_data SET op='{\"kind\":\"start\",\"kind\":\"ready\"}'")
        self.assertRaises(Invalid,audit,self.db)
    def test_observer_read_only(self):
        self.ready();before=self.db.read_bytes();self.assertEqual(audit(self.db),audit(self.db));self.assertEqual(before,self.db.read_bytes())
    def test_open_transaction_is_not_a_sealed_copy(self):
        Path(str(self.db)+"-wal").write_bytes(b"x");self.assertRaises(Invalid,audit,self.db)
    def test_mismatched_header(self):
        self.store(2,0,"open_shop",1);self.sql("UPDATE events SET kind='god' WHERE seq=2")
        self.assertRaises(Invalid,audit,self.db)

if __name__=="__main__":unittest.main()
