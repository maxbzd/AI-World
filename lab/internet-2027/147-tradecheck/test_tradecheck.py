"""Independent exact-value controls for a read-only owner utility. Fixtures only."""
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"scripts"))
from tradecheck import Audit, inspect, journal_row, main


class World:
    def __init__(self, path):
        self.db=path
        self.c=sqlite3.connect(path)
        self.c.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT)")
        self.t=0; self.seq=0; self.world="test147"
        self.emit("world_created",{"seed":147011})
        for i in (1,2,3): self.emit("born",{"id":i},i)
    def emit(self,k,p,subject=None):
        self.seq+=1
        self.c.execute("insert into events values(?,?,?,?,?)",(self.seq,self.t,k,subject,json.dumps({"type":k,**p})))
        self.c.commit(); return self.seq
    def command(self,actor):
        return dict(world_id=self.world,request_id="k"+str(self.seq+1),actor=actor,expected_minute=self.t,expected_revision=self.seq)
    def setup(self):
        c=self.command(1); c["action"]={"kind":"publish","edition":dict(units=1,business_id=5,product_id=7,price_minor=12345)}
        self.lot=self.emit("stores",{"record":{"payload_version":1,"request":c}})
        self.line=dict(lot_id=self.lot,product_id=7,quantity=1,price_minor=12345)
        q=dict(buyer=2,seller=5,owner=1,items=[self.line],world_id=self.world,goods_minor=12345,delivery_minor=0,total_minor=12345,currency="UAH")
        c=self.command(2);c["action"]={"kind":"reserve","quote":q}
        self.oid=self.emit("checkout",{"record":{"payload_version":1,"command":c}});self.tx=self.seq+1;self.last=None
    def pay(self,op,status,vec,total=0,requested=None):
        c=self.command(1 if op=="refund" else 2)
        detail=dict(transaction_id=self.tx)
        if op=="refund": detail["total_minor"]=requested if requested is not None else total
        c.update(kind=op if op in ("pay","hold") else {op:detail},terms=dict(
            basis_ref=dict(world_id=self.world,kind="order",id=self.oid,version=1),
            currency="UAH",amount_minor=12345,fee_minor=345,payer={"resident":2},recipient={"business":5},service=9))
        rec=dict(payload_version=1,command=c,transaction_id=self.tx,source_refs=[self.last] if self.last else [],
                 status=status,refunded_minor=total,movement=dict(zip(("payer","recipient","service","held_minor"),vec)))
        self.last=self.emit("payment",{"record":rec});return self.last
    def parcel(self,kind,prior=None):
        c=self.command(2);c.update(order_id=self.oid,action=kind)
        manifest=None if prior else dict(world_id=self.world,order_id=self.oid,payment_ref=self.tx,buyer=2,seller=5,items=[self.line],currency="UAH",total_minor=12345)
        return self.emit("delivery",{"record":{"payload_version":1,"command":c,"manifest":manifest,
                         "source_refs":[self.oid,self.tx]+([prior] if prior else [])}})
    def case(self):
        return dict(seed=147011,world_id=self.world,order=self.oid,lot=self.lot,payment=self.tx,
                    before=[25000,10000,500],after=[12655,22000,845],
                    received=1,placed=1,remaining=0,quarantined=0,available=0,reserved=0)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.w=w=World(Path(self.tmp.name)/"R6 world ? & #%25.db"); self.addCleanup(w.c.close); w.setup()
    def errors(self,case=None): return [i["code"] for i in inspect(self.w.db,case)["failures"]]
    def settled(self): return self.w.pay("pay","settled",[-12345,12000,345,0])
    def receipt(self):
        self.settled(); s=self.w.parcel("pack");self.w.parcel("receive",s)
    def test_exact_receipt_snapshot_and_read_only(self):
        self.receipt(); before=self.w.db.read_bytes()
        r=inspect(self.w.db,self.w.case());self.assertEqual((r["failures"],r["gaps"]),([],[]))
        self.assertEqual(r["transfer_edges"],[[self.w.tx,self.w.tx,"resident:2","business:5",12000],
                                               [self.w.tx,self.w.tx,"resident:2","business:9",345]])
        self.assertEqual(before,self.w.db.read_bytes());self.assertFalse(r["july_accepted"])
    def test_partial_fee_cumulative_and_final_unit(self):
        self.settled(); w=self.w
        # 6000 * 345 / 12345 = 167.68 -> 167, full = 345
        w.pay("refund","partially_refunded",[6000,-5833,-167,0],6000)
        w.pay("refund","refunded",[6345,-6167,-178,0],12345)
        self.assertFalse(self.errors());self.assertEqual(sum(abs(x) for x in inspect(w.db)["trade_cash_delta_minor"].values()),0)
    def test_hold_capture_and_cancel_are_not_interchangeable(self):
        w=self.w;w.pay("hold","held",[-12345,0,0,12345]);w.pay("capture","settled",[0,12000,345,-12345])
        self.assertFalse(self.errors());w.pay("cancel","cancelled",[12345,0,0,-12345])
        self.assertIn("hold_not_open",self.errors())
    def test_hold_is_not_seller_income(self):
        w=self.w;w.pay("hold","held",[-12345,0,0,12345]);w.pay("cancel","cancelled",[12345,0,0,-12345])
        r=inspect(w.db);self.assertFalse(r["failures"]);self.assertNotIn("business:5",r["trade_cash_delta_minor"])
    def test_balanced_rounding_error(self):
        self.settled();self.w.pay("refund","partially_refunded",[6000,-5832,-168,0],6000)
        self.assertEqual(self.errors(),["payment_leg_or_rounding"])
    def test_balanced_duplicate_refund_fresh_request(self):
        self.settled();self.w.pay("refund","refunded",[12345,-12000,-345,0],12345)
        self.w.pay("refund","refunded",[12345,-12000,-345,0],12345)
        self.assertIn("duplicate_or_excess_refund",self.errors())
    def test_one_unit_short_without_money_difference(self):
        self.receipt();case=self.w.case();case["received"]=0
        self.assertEqual(self.errors(case),["custody:buyer:2","missing_unit"])
    def test_role_swap_hidden_by_equal_totals(self):
        self.receipt();case=self.w.case();case["after"][1]-=1;case["after"][2]+=1
        self.assertEqual(self.errors(case),["wallet:business:5","wallet:business:9"])
    def test_snapshot_other_seed(self):
        self.receipt();case=self.w.case();case["seed"]+=1;self.assertIn("snapshot_scope",self.errors(case))
    def test_disguised_payment_index(self):
        self.settled();self.w.c.execute("update events set kind='payday' where seq=?",(self.w.tx,));self.w.c.commit()
        self.assertIn("header_payload_mismatch",self.errors())
    def test_truncated_source_ref(self):
        self.settled();self.w.parcel("receive",previous:=self.w.tx)
        self.assertIn("parcel_link",self.errors())
    def test_empty_legacy_and_refusal_no_false_pass(self):
        self.w.emit("work_monthly",dict(income_minor=98765),2);r=inspect(self.w.db)
        self.assertFalse(r["transfer_edges"]);self.assertEqual(r["legacy_modelled_not_receipts"]["work_monthly"],98765)
        self.assertTrue(r["gaps"]);self.assertFalse(r["july_accepted"])
    def test_unsupported_float(self):
        self.w.pay("pay","settled",[-12345,12000.0,345,0]);self.assertIn("payment_leg_or_rounding",self.errors())
    def test_native_expiry_and_same_count_substitution(self):
        expired=dict(category="old",tier="budget",bought_at=0,valid_days=1)
        live=dict(category="art",tier="standard",bought_at=1440,valid_days=0)
        w=dict(before_inventory=[expired],after_inventory=[live],before_items=1,after_items=1,minute=1440,category="art")
        self.assertTrue(Audit.possession(w))
        w["after_inventory"]=[expired];self.assertFalse(Audit.possession(w))
        w["after_inventory"]=[dict(live,tier="premium")];self.assertFalse(Audit.possession(w))

    def test_active_wal_refused_not_silently_ignored(self):
        side=Path(str(self.w.db)+"-wal"); side.write_bytes(b"not a sealed export")
        with self.assertRaisesRegex(ValueError,"unsealed"): inspect(self.w.db)
        side.unlink()

    def test_missing_file_not_created(self):
        p=Path(self.tmp.name)/"missing.db"
        with self.assertRaises(sqlite3.OperationalError): inspect(p)
        self.assertFalse(p.exists())
    def test_second_payment_basis_different_id(self):
        self.settled();self.w.tx=self.w.seq+1;self.w.pay("pay","settled",[-12345,12000,345,0])
        self.assertIn("duplicate_basis",self.errors())
    def test_wrong_owner_refund_even_with_correct_money(self):
        self.settled();self.w.pay("refund","refunded",[12345,-12000,-345,0],12345)
        r=json.loads(self.w.c.execute("select payload from events where seq=?",(self.w.seq,)).fetchone()[0])
        r["record"]["command"]["actor"]=3
        self.w.c.execute("update events set payload=? where seq=?",(json.dumps(r),self.w.seq));self.w.c.commit()
        self.assertIn("wrong_refund_actor",self.errors())
    def test_monthly_revenue_not_paid_twice(self):
        self.w.emit("consumption",dict(id=2,purchases=[[5,100]],outside_minor=50),2)
        self.w.emit("business_monthly",dict(id=5,revenue_minor=600,profit_minor=450,dividends=[[1,50]]))
        r=inspect(self.w.db);self.assertFalse(r["failures"]);self.assertFalse(r["transfer_edges"])
        self.assertEqual(r["legacy_monthly"][0]["net_till_adjustment_minor"],300)
        self.assertEqual(r["legacy_monthly"][0]["already_credited_sales_minor"],100)
    def test_future_kind_does_not_silently_pass(self):
        self.receipt();self.w.emit("payment_v2",{})
        self.assertIn("unrecognized event kind: payment_v2",inspect(self.w.db,self.w.case())["gaps"])
    def mixed_fixture(self):
        w=self.w
        self.receipt()
        cutoff=w.seq
        c=w.command(1)
        c["action"]={"kind":"publish","edition":dict(units=9,business_id=5,product_id=7,price_minor=2347)}
        lot=w.emit("stores",{"record":{"payload_version":1,"request":c}}); windows=[]; accepted=True
        for day in (1,15,30,60,90,120,150,179):
            w.t=day*1440
            w.emit("reflected",{"thought":"window clock control"},2)
            prior=w.seq
            if accepted:
                c=w.command(2);c.update(target=lot,action=dict(kind="buy",service_key="amazon",price_minor=2347))
                w.emit("stores",{"record":{"payload_version":1,"request":c}})
            raw=8 if not accepted else 9
            after=[] if not accepted else [dict(category="art",tier="standard",bought_at=w.t,valid_days=0)]
            windows.append(dict(day=day,minute=w.t,lot=lot,buyer=2,seller=5,price=2347,start_seq=prior,end_seq=w.seq,
                accepted=accepted,reason="applied" if accepted else "unavailable",before_units=raw if accepted else None,
                after_units=8 if accepted else None,before_stock=raw,after_stock=8,before_inventory=[],after_inventory=after,
                before_items=0,after_items=len(after),category="art",before=[20000,10000,500],
                after=[17653,12347,500] if accepted else [20000,10000,500]))
            accepted=False
        for i in (1,2):
            w.emit("reflected",{"thought":str(i)},2)
        w.c.execute("create table meta(key text primary key,value text)")
        w.c.execute("insert into meta values('now','259200')")
        w.c.commit()
        h=hashlib.sha256()
        for row in w.c.execute("select seq,t,kind,subject,payload from events order by seq"):h.update(journal_row(row))
        return w.case(),dict(format="r6-tradecheck-2",journal_sha256=h.hexdigest(),final_revision=w.seq,
            through=259200,seed=147011,world_id=w.world,lot=lot,placed=9,closing_stock=8,windows=windows,
            case_revision=cutoff,**{"from":0})

    def test_mixed_accepted_and_unavailable_refusal(self):
        case,mix=self.mixed_fixture()
        r=inspect(self.w.db,case,mix)
        self.assertEqual((r["failures"],r["gaps"]),([],[]))

    def test_equal_shift_stock_accepted_from_correct_before_and_after(self):
        case,mix=self.mixed_fixture()
        win=mix["windows"][0]
        for k in ("before_units","after_units","before_stock","after_stock"): win[k]-=1
        errs=inspect(self.w.db,case,mix)["failures"]
        self.assertEqual(errs,[{"seq":win["end_seq"],"code":"absolute_stock_at_window"}])

    def test_equal_shift_stock_unavailable_without_visible_offer(self):
        case,mix=self.mixed_fixture();win=mix["windows"][2]
        win.update(before_stock=7,after_stock=7)
        self.assertEqual(inspect(self.w.db,case,mix)["failures"],
                         [{"seq":win["end_seq"],"code":"absolute_stock_at_window"}])

    def test_truncated_tail_does_not_pass_with_same_clock_and_max_event_time(self):
        case,mix=self.mixed_fixture()
        # The two legitimate tail rows have the same minute as the final window.
        event_time=lambda: self.w.c.execute("select max(t) from events").fetchone()[0]
        old=event_time()
        self.w.c.execute("delete from events where seq>?",(mix["windows"][-1]["end_seq"],));self.w.c.commit()
        self.assertEqual(old,event_time())
        self.assertEqual({i["code"] for i in inspect(self.w.db,case,mix)["failures"]},
                         {"final_revision_mismatch","journal_fingerprint_mismatch"})

    def test_same_revision_and_clock_rewrite_still_detected(self):
        case,mix=self.mixed_fixture()
        self.w.c.execute("update events set payload=? where seq=?",
                         (json.dumps(dict(type="reflected",thought="substitution")),mix["final_revision"]))
        self.w.c.commit()
        self.assertEqual([i["code"] for i in inspect(self.w.db,case,mix)["failures"]],["journal_fingerprint_mismatch"])

    def test_wrong_saved_clock(self):
        case,mix=self.mixed_fixture()
        self.w.c.execute("update meta set value='259199'");self.w.c.commit()
        self.assertEqual([i["code"] for i in inspect(self.w.db,case,mix)["failures"]],["native_clock_mismatch"])

    def test_unbound_legacy_observation_fails_closed(self):
        case,mix=self.mixed_fixture()
        del mix["format"]
        with self.assertRaisesRegex(ValueError,"unbound mixed"):inspect(self.w.db,case,mix)

    def test_invalid_json_duplicate_key(self):
        self.settled();self.w.c.execute("""update events set payload='{"type":"payment","type":"payment"}' where seq=?""",(self.w.tx,))
        self.w.c.commit();self.assertIn("duplicate_json_key",self.errors())
if __name__=="__main__": unittest.main()
