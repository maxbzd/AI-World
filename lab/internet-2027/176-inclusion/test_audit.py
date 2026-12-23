import json, sqlite3, unittest
from audit import audit, PREFIX, UINT32_MAX


def busy(i):return [i,{"type":"life","record":{"change":"busy"}}]


class Audit(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("CREATE TABLE events(seq integer primary key,t,kind,payload); CREATE TABLE meta(key,value); INSERT INTO meta VALUES('now',1440)")
        self.add({"type":"world_created","seed":1,"start":0,"pack_hash":8264747651685679731})
        for i in (1,2): self.add({"type":"born","id":i,"born":-16000000,"real":False,"profession":"builder","cash_minor":1000})

    def tearDown(self): self.db.close()
    def add(self,e,t=0):
        self.db.execute("INSERT INTO events(t,kind,payload) VALUES(?,?,?)",(t,e["type"],json.dumps(e)))
    def act(self,p,fx,ok=True,t=600):
        self.add({"type":"action_resolved","id":1,"intent":PREFIX+"test","actions":[{"primitive":p,"effects":fx,"minutes":60,"ok":ok,"price":{"minor":100,"category":"transit_pass_month","tier":"budget"}}]},t)
    def test_no_show_is_not_a_meeting(self):
        self.act({"kind":"meet","who":2},[[1,{"type":"relation","with":2,"d":-.03}],busy(1)])
        r=audit(self.db); self.assertEqual(r["routes"],{"meet:missed":1}); self.assertEqual(r["groups"]["all"]["met"],0)
    def test_success_requires_effect_not_ok(self):
        self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},[])
        with self.assertRaisesRegex(ValueError,"unsupported"):audit(self.db)
    def test_duplicate_pass_rejected(self):
        fx=[[1,{"type":"cash","amount":-100}],[1,{"type":"gain_item","category":"transit_pass_month","tier":"budget","valid_days":30}]]
        self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},fx);self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},fx)
        with self.assertRaisesRegex(ValueError,"already owned"):audit(self.db)
    def test_wrong_debit_rejected(self):
        self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},[[1,{"type":"cash","amount":-99}],[1,{"type":"gain_item","category":"transit_pass_month","tier":"budget","valid_days":30}]])
        with self.assertRaisesRegex(ValueError,"debit"):audit(self.db)
    def test_two_debits_with_matching_sum_rejected(self):
        self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},[[1,{"type":"cash","amount":-80}],[1,{"type":"cash","amount":-20}],
            [1,{"type":"gain_item","category":"transit_pass_month","tier":"budget","valid_days":30}]])
        with self.assertRaisesRegex(ValueError,"one debit"):audit(self.db)
    def test_one_sided_meeting_rejected(self):
        self.act({"kind":"meet","who":2},[[2,{"type":"relation","with":1,"d":.1}]])
        with self.assertRaisesRegex(ValueError,"reciprocal"):audit(self.db)
    def test_unsuccessful_sale_cannot_take_money(self):
        self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},[[1,{"type":"cash","amount":-100}]],False)
        with self.assertRaisesRegex(ValueError,"refusal changed"):audit(self.db)
    def test_refuse_private_world(self):
        self.add({"type":"born","id":3,"real":True})
        with self.assertRaisesRegex(ValueError,"fictional"):audit(self.db)
    def test_empty_population_is_not_evidence(self):
        self.db.execute("DELETE FROM events WHERE kind='born'")
        with self.assertRaisesRegex(ValueError,"empty"):audit(self.db)
    def test_two_participants_one_meeting(self):
        self.act({"kind":"meet","who":2},[[1,{"type":"relation","with":2,"d":.1}],[2,{"type":"relation","with":1,"d":.1}],busy(1),busy(2)])
        r=audit(self.db); self.assertEqual(r["routes"],{"meet:effect":1});self.assertEqual(r["groups"]["all"]["met"],2)

    def test_cashier_rejects_foreign_debit_and_extra_entitlement(self):
        p={"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None}
        gain={"type":"gain_item","category":p["category"],"tier":"budget","valid_days":30}
        for extra in [[2,{"type":"cash","amount":-100}],[2,gain]]:
            with self.subTest(extra=extra):
                self.act(p,[[1,{"type":"cash","amount":-100}],[1,gain],extra])
                with self.assertRaisesRegex(ValueError,"only for the buyer"):audit(self.db)
                self.db.execute("delete from events where kind='action_resolved'")
    def test_granted_pass_must_match_tier_and_term(self):
        for tier,days in [("premium",30),("budget",1),("budget",31)]:
            with self.subTest(tier=tier,days=days):
                self.act({"kind":"buy","category":"transit_pass_month","tier":"budget","seller":None},
                         [[1,{"type":"cash","amount":-100}],[1,{"type":"gain_item","category":"transit_pass_month","tier":tier,"valid_days":days}]])
                with self.assertRaisesRegex(ValueError,"tier|validity"):audit(self.db)
                self.db.execute("delete from events where kind='action_resolved'")
    def test_all_meetings_checked_even_after_good_witness(self):
        p={"kind":"meet","who":2}; pair=[[1,{"type":"relation","with":2,"d":.1}],[2,{"type":"relation","with":1,"d":.1}]]
        self.act(p,pair+[busy(1),busy(2)]); self.act(p,pair+[busy(1)])
        with self.assertRaisesRegex(ValueError,"participant busy"):audit(self.db)
    def test_no_show_busy_only_initiator(self):
        for effects in [[],[busy(2)],[busy(1),busy(2)]]:
            self.act({"kind":"meet","who":2},[[1,{"type":"relation","with":2,"d":-.03}]]+effects)
            with self.assertRaisesRegex(ValueError,"participant busy"):audit(self.db)
            self.db.execute("delete from events where kind='action_resolved'")
    def test_direct_is_distinct_from_emitted_per_effect_origin(self):
        self.add({"type":"action_resolved","intent":"test","id":1,"actions":[{"primitive":{"kind":"leisure","activity":"invite"},"ok":True,
            "effects":[[2,{"type":"message","to":1}],[2,{"type":"message","to":1}],[1,{"type":"post"}]]}]})
        self.add({"type":"effects","id":1,"effects":[[2,{"type":"message","to":1}]]})
        gr=audit(self.db)["groups"]
        self.assertEqual((gr["all"]["direct_messages"],gr["all"]["emitted_messages"],gr["all"]["posts"]),(0,3,1))
        self.assertEqual((gr["direct_plus_posts:0-1"]["n"],gr["emitted_plus_posts:2+"]["n"]),(2,1))
        self.assertEqual(gr["emitted_plus_posts:2+"]["posts"],0)
        self.assertEqual(gr["all"]["invite_messages"],2)
    def test_legacy_provenance_checked_against_separate_exact_twin(self):
        reference=sqlite3.connect(":memory:")
        self.addCleanup(reference.close); self.db.commit(); self.db.backup(reference)
        self.db.execute("update events set payload=json_remove(payload,'$.real') where kind='born'")
        with self.assertRaisesRegex(ValueError,"unknown legacy provenance"):audit(self.db)
        self.assertEqual(audit(self.db,reference)["groups"]["all"]["n"],2)
        self.db.execute("update events set payload=json_set(payload,'$.cash_minor',1001) where seq=2")
        with self.assertRaisesRegex(ValueError,"reference journal mismatch"):audit(self.db,reference)
    def test_unmarked_twin_cannot_attest_to_legacy_birth(self):
        self.db.execute("update events set payload=json_remove(payload,'$.real') where kind='born'")
        with self.assertRaisesRegex(ValueError,"reference is not explicitly fictional"):audit(self.db,self.db)
    def test_explicit_real_or_null_never_overridden(self):
        for value in [True,None,0]:
            self.add({"type":"born","id":3,"real":value})
            with self.assertRaisesRegex(ValueError,"not an explicitly fictional"):audit(self.db,self.db)
            self.db.execute("delete from events where seq=4")

    def session(self, who=1, subject="planning", activity="book", t=600, minutes=60, total=60, skill_at=None):
        return [who, {"type":"life","record":{"change":"session","entry":{"activity":activity,
                "subject":subject,"at":t,"minutes":minutes},
                "skill":{"minutes":total,"at":t if skill_at is None else skill_at,"theory":0.0}}}]
    def prior(self, **kwargs):
        self.add({"type":"effects","id":1,"effects":[self.session(**kwargs)]},kwargs["t"])
    def read(self, *sessions, t=600, subject="planning"):
        self.act({"kind":"leisure","activity":"book","subject":subject},list(sessions),t=t)
    def test_book_first_then_repeat_and_prior_work(self):
        self.prior(activity="work",minutes=480,total=9,t=50)
        self.prior(who=2,activity="experience",total=120,t=70)
        self.prior(subject="finance",activity="practice",total=100,t=80)
        self.read(self.session(total=69))
        self.prior(activity="work",minutes=480,total=78,t=900)
        self.read(self.session(t=2200,total=138),t=2200)
        self.db.execute("update meta set value=3000 where key='now'")
        self.assertEqual(audit(self.db)["routes"],{"leisure:effect":2})
    def test_book_invalid_minutes_and_timestamp_are_independent(self):
        for total,at in [(60,599),(0,600),(0,0),(61,600),(True,600)]:
            with self.subTest(total=total,at=at):
                self.read(self.session(total=total,skill_at=at))
                with self.assertRaisesRegex(ValueError,"book skill timestamp|book skill minutes"):audit(self.db)
                self.db.execute("delete from events where kind='action_resolved'")
    def test_book_snapshot_must_include_prior_experience(self):
        self.prior(activity="work",minutes=480,total=9,t=50)
        self.read(self.session(total=60))
        with self.assertRaisesRegex(ValueError,"prior snapshot"):audit(self.db)
    def test_repeated_book_snapshot_rejected(self):
        self.read(self.session())
        self.read(self.session(t=2100,total=60),t=2100)
        with self.assertRaisesRegex(ValueError,"prior snapshot"):audit(self.db)
    def test_book_requires_selected_subject_resident_and_single_effect(self):
        for fx in ([self.session(who=2)],[self.session(subject="finance")],
                   [self.session(),self.session(activity="work",total=61)]):
            with self.subTest(fx=fx):
                self.read(*fx)
                with self.assertRaisesRegex(ValueError,"selected subject and resident"):audit(self.db)
                self.db.execute("delete from events where kind='action_resolved'")
    def test_book_without_skill_or_wrong_entry_time_rejected(self):
        for fx in [self.session(),self.session(t=599)]:
            rec=fx[1]["record"]
            if rec["entry"]["at"]==600:rec["skill"]=None
            self.read(fx)
            with self.assertRaisesRegex(ValueError,"lacks a skill|timestamp"):audit(self.db)
            self.db.execute("delete from events where kind='action_resolved'")
    def test_book_saturates_like_native_u32(self):
        self.prior(activity="experience",total=UINT32_MAX-5,t=50)
        self.read(self.session(total=UINT32_MAX))
        self.assertEqual(audit(self.db)["routes"],{"leisure:effect":1})
    def test_native_non_module_book_is_checked_against_saved_experience(self):
        self.prior(activity="work",minutes=480,total=9,t=50)
        self.add({"type":"action_resolved","id":1,"intent":"ordinary","actions":[
            {"primitive":{"kind":"spend_time","activity":"learn"},"ok":True,"minutes":100,
             "effects":[self.session(t=600,total=60)]}]},600)
        with self.assertRaisesRegex(ValueError,"prior snapshot"):audit(self.db)


if __name__=="__main__": unittest.main()
