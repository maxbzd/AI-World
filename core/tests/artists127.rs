//! #127 adversarial owner/replay checks. A fixture clock isolates contract
//! boundaries here; lab runs instead advance a real seven-day R6 world.
use aiworld_core::{
    artists::{Credit, Desk, Request, Role, split},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::{
        Arc, Barrier,
        atomic::{AtomicU32, Ordering},
    },
};

static NEXT: AtomicU32 = AtomicU32::new(0);
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

struct Fixture {
    dir: PathBuf,
    db: PathBuf,
    slot: i64,
    a: u32,
    b: u32,
    buyer: u32,
    studio: i64,
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}
impl Fixture {
    fn new() -> Self {
        let dir = loop {
            let dir = std::env::temp_dir().join(format!(
                "artists127-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match std::fs::create_dir(&dir) {
                Ok(()) => break dir,
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => panic!("{e}"),
            }
        };
        let db = dir.join("fixture.db");
        let sim = Sim::create(&db, pack(), 127001, 16, brain()).unwrap();
        let start = sim.world.start.0;
        drop(sim);
        let slot = start - start.rem_euclid(1440) + 1440 + 21 * 60;
        let mut f = Self {
            dir,
            db,
            slot,
            a: 0,
            b: 0,
            buyer: 0,
            studio: 0,
        };
        f.at(slot - 1);
        let state = f.desk().read().unwrap().owner_view();
        let mut ids = state["people"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|p| p["can_record"] == true && p["cash_minor"].as_i64().unwrap() >= 12345)
            .map(|p| p["id"].as_u64().unwrap() as u32);
        f.a = ids.next().unwrap();
        f.b = ids.next().unwrap();
        f.buyer = ids.next().unwrap();
        f.studio = f.ok(f.a, json!({"kind":"found","title":"Вне смены"}))["seq"]
            .as_i64()
            .unwrap();
        f.invite();
        f
    }
    fn at(&self, t: i64) {
        self.sql()
            .execute("UPDATE meta SET value=?1 WHERE key='now'", [t.to_string()])
            .unwrap();
    }
    fn sql(&self) -> Connection {
        Connection::open(&self.db).unwrap()
    }
    fn desk(&self) -> Desk {
        Desk::new(&self.db, true)
    }
    fn req(&self, actor: u32, action: Value) -> Request {
        let stamp = self.desk().read().unwrap().stamp;
        serde_json::from_value(json!({"request_id":format!("r{}",stamp.expected_revision),"stamp":stamp,"actor":actor,"action":action})).unwrap()
    }
    fn ok(&self, actor: u32, action: Value) -> Value {
        let req = self.req(actor, action);
        let before = self.desk().read().unwrap().owner_view();
        let preview = self.desk().submit(req.clone(), false).unwrap();
        assert_eq!(preview["status"], "preview");
        assert_eq!(self.desk().read().unwrap().owner_view(), before);
        let got = self.desk().submit(req, true).unwrap();
        assert_eq!(got["status"], "applied");
        assert_eq!(preview["effect"], got["effect"]);
        got
    }
    fn refuse(&self, actor: u32, action: Value, why: &str) {
        let before = self.desk().read().unwrap().owner_view();
        for confirm in [false, true] {
            let err = self
                .desk()
                .submit(self.req(actor, action.clone()), confirm)
                .unwrap_err()
                .to_string();
            assert_eq!(err, why);
        }
        assert_eq!(self.desk().read().unwrap().owner_view(), before);
    }
    fn invite(&self) {
        self.ok(
            self.a,
            json!({"kind":"invite","studio":self.studio,"member":self.b}),
        );
        self.ok(self.b, json!({"kind":"join","studio":self.studio}));
    }
    fn leave(&self) {
        self.ok(self.b, json!({"kind":"leave","studio":self.studio}));
    }
    fn plan(&self, fee: i64) -> Value {
        json!({"kind":"plan","deal":{"studio":self.studio,"title":"Медленный проспект","slot":self.slot,"deadline":self.slot+60,
            "patron":(fee>0).then_some(self.buyer),"fee_minor":fee,"cast":[
            {"member":self.a,"roles":["organizer","author"],"bps":if fee==0{0}else{5000}},
            {"member":self.b,"roles":["director","editor","performer"],"bps":if fee==0{0}else{5000}}]}})
    }
    fn first(&self, p: i64) -> Value {
        json!({"kind":"sign","project":p,"after_exit":true,"parts":[{"role":"author","notes":[1,2,3,4,5,6,1,2]},{"role":"organizer","repeats":2}]})
    }
    fn second(&self, p: i64, exit: bool) -> Value {
        json!({"kind":"sign","project":p,"after_exit":exit,"parts":[{"role":"director","bpm":116},{"role":"editor","rotate":2},{"role":"performer","accents":[3,1,2,4,5,1,2,7]}]})
    }
    fn signed(&self, fee: i64, exit: bool) -> i64 {
        let p = self.ok(self.a, self.plan(fee))["seq"].as_i64().unwrap();
        self.ok(self.a, self.first(p));
        self.ok(self.b, self.second(p, exit));
        p
    }
    fn recorded(&self, fee: i64, exit: bool) -> i64 {
        let p = self.signed(fee, exit);
        self.at(self.slot);
        let rec = self.ok(self.a, json!({"kind":"record","project":p}));
        assert_eq!(
            rec["effect"]["mix"],
            json!({"notes":[3,4,5,6,1,2,1,2],"accents":[2,4,5,1,2,7,3,1],"bpm":116,"repeats":2})
        );
        assert_eq!(rec["cost_minutes"], 90);
        for id in [self.a, self.b] {
            let s = self.desk().read().unwrap();
            let path = &s.world.paths[&id];
            assert_eq!(path.last_session, Some(SimTime(self.slot)));
            assert_eq!(
                path.history
                    .iter()
                    .filter(|e| e.activity == "ensemble")
                    .map(|e| e.minutes)
                    .sum::<i64>(),
                45
            );
        }
        assert!(self.desk().read().unwrap().catalog().is_empty());
        p
    }
}
#[test]
fn largest_remainders_conserve_even_for_tiny_rewards() {
    let credit = |member, bps| Credit {
        member,
        roles: vec![Role::Director],
        bps,
    };
    for share in 1..10000 {
        for fee in [1, 2, 12_345, 100_000_000] {
            let mut cast = [credit(9, share), credit(7, 10_000 - share)];
            let got = split(&cast, fee).unwrap();
            assert!(got.iter().all(|p| p.amount_minor >= 0));
            assert_eq!(got[0].amount_minor + got[1].amount_minor, fee);
            if share == 5000 {
                assert_eq!(got[0].member, 7);
                assert_eq!(got[0].amount_minor, (fee + 1) / 2);
            }
            cast.reverse();
            assert_eq!(got, split(&cast, fee).unwrap());
        }
    }
    assert!(split(&[credit(7, 1), credit(7, 9999)], 1).is_err());
    assert!(split(&[credit(2, 0), credit(7, 0)], 0).unwrap().is_empty());
    assert!(split(&[credit(2, 1), credit(7, 9999)], 0).is_err());
    assert!(split(&[credit(2, 1), credit(7, 9999)], i64::MAX).is_err());
}
#[test]
fn pays_signed_people_once_after_departure_with_parallel_retry() {
    let f = Fixture::new();
    let p = f.recorded(12345, true);
    let act = json!({"kind":"release","project":p});
    f.leave();
    f.refuse(f.buyer, act.clone(), "NotReady");
    f.at(f.slot + 45);
    f.refuse(f.a, act.clone(), "WrongBuyer");
    let request = f.req(f.buyer, act.clone());
    let old = f.desk().read().unwrap();
    let gate = Arc::new(Barrier::new(2));
    let handles: Vec<_> = (0..2)
        .map(|_| {
            let (gate, desk, r) = (gate.clone(), f.desk(), request.clone());
            std::thread::spawn(move || {
                gate.wait();
                desk.submit(r, true).unwrap()
            })
        })
        .collect();
    let mut outcomes = handles
        .into_iter()
        .map(|h| h.join().unwrap())
        .collect::<Vec<_>>();
    outcomes.sort_by_key(|v| v["status"].to_string());
    assert_eq!(outcomes[0]["status"], "applied");
    assert_eq!(outcomes[1]["status"], "replayed");
    assert_eq!(outcomes[0]["seq"], outcomes[1]["seq"]);
    assert_eq!(outcomes[1]["new_transfers"], json!([]));
    let after = f.desk().read().unwrap();
    let w = Sim::open_saved(&f.db, pack(), brain()).unwrap().world;
    for (id, delta) in [(f.buyer, -12345), (f.a, 6173), (f.b, 6172)] {
        assert_eq!(
            w.residents[&id].cash_minor - old.world.residents[&id].cash_minor,
            delta
        );
        assert_eq!(
            w.residents[&id].cash_minor,
            after.world.residents[&id].cash_minor
        );
    }
    assert_eq!(
        after.stamp.expected_revision,
        old.stamp.expected_revision + 1
    );
    let catalog = after.catalog();
    assert_eq!(catalog.len(), 1);
    for word in [
        "cash_minor",
        "parts",
        "patron",
        "fee_minor",
        "bps",
        "request_id",
        "signed",
    ] {
        assert!(!catalog[0].to_string().contains(word));
    }
    assert_eq!(catalog[0]["credits"][1]["member"], f.b);
    f.refuse(f.buyer, act, "Closed");
}
#[test]
fn exit_is_not_undone_by_rejoining() {
    let f = Fixture::new();
    let p = f.recorded(12345, false);
    f.at(f.slot + 45);
    f.leave();
    for _ in 0..2 {
        f.refuse(
            f.buyer,
            json!({"kind":"release","project":p}),
            "GrantExpired",
        );
        if !f.desk().read().unwrap().owner_view()["studios"][f.studio.to_string()]["members"]
            [f.b.to_string()]
        .is_number()
        {
            f.invite();
        }
    }
    f.ok(f.a, json!({"kind":"cancel","project":p}));
    assert!(f.desk().read().unwrap().catalog().is_empty());
}
#[test]
fn no_work_without_signatures_and_no_duplicate_parts() {
    let f = Fixture::new();
    let mut bad = f.plan(12345);
    bad["deal"]["cast"][0]["bps"] = json!(5001);
    f.refuse(f.a, bad, "BadShares");
    let mut bad = f.plan(12345);
    bad["deal"]["cast"][1]["roles"][0] = json!("author");
    f.refuse(f.a, bad, "DuplicateRole");
    let mut bad = f.plan(12345);
    bad["deal"]["deadline"] = json!(f.slot + 44);
    f.refuse(f.a, bad, "BadDates");
    let p = f.ok(f.a, f.plan(0))["seq"].as_i64().unwrap();
    let mut bad = f.first(p);
    bad["parts"][0]["notes"] = json!([0, 0, 0, 0, 0, 0, 0, 0]);
    f.refuse(f.a, bad, "BadContribution");
    f.ok(f.a, f.first(p));
    f.refuse(f.a, f.first(p), "NotSignable");
    f.refuse(f.buyer, f.second(p, true), "NotCast");
    f.at(f.slot);
    f.refuse(f.a, json!({"kind":"record","project":p}), "MissingConsent");
    f.at(f.slot + 1);
    assert_eq!(
        f.desk().read().unwrap().owner_view()["phases"][p.to_string()],
        "missed"
    );
    f.refuse(f.b, f.second(p, true), "NotSignable");
    f.refuse(f.a, json!({"kind":"record","project":p}), "NotSession");
    f.ok(f.b, json!({"kind":"cancel","project":p}));
}
#[test]
fn no_automatic_substitute_for_a_member_who_left_before_the_session() {
    let f = Fixture::new();
    let p = f.signed(12345, true);
    f.leave();
    f.invite();
    f.at(f.slot);
    f.refuse(f.a, json!({"kind":"record","project":p}), "ChangedCast");
}
#[test]
fn amateur_work_uses_the_same_session_budget_without_transfers() {
    let f = Fixture::new();
    let p = f.signed(0, true);
    let q = f.signed(0, true);
    f.at(f.slot);
    f.ok(f.a, json!({"kind":"record","project":p}));
    f.refuse(f.a, json!({"kind":"record","project":q}), "Busy");
    f.at(f.slot + 45);
    let result = f.ok(f.a, json!({"kind":"release","project":p}));
    assert_eq!(result["effect"]["transfers"], json!([]));
}
#[test]
fn unfunded_or_expired_is_not_paid() {
    let f = Fixture::new();
    let p = f.recorded(100_000_000, true);
    f.at(f.slot + 45);
    f.refuse(
        f.buyer,
        json!({"kind":"release","project":p}),
        "InsufficientFunds",
    );
    f.at(f.slot + 61);
    f.refuse(f.buyer, json!({"kind":"release","project":p}), "NotReady");
}
#[test]
fn rollback_then_reopen_respects_world_stamp_and_rejects_a_forged_receipt() {
    let f = Fixture::new();
    let p = f.recorded(12345, true);
    f.at(f.slot + 45);
    let r = f.req(f.buyer, json!({"kind":"release","project":p}));
    let other = f.dir.join("other.db");
    std::fs::copy(&f.db, &other).unwrap();
    assert_eq!(
        Desk::new(&other, true)
            .submit(r.clone(), true)
            .unwrap_err()
            .to_string(),
        "WrongWorld"
    );
    assert_eq!(
        Desk::new(&f.db, false)
            .submit(r.clone(), true)
            .unwrap_err()
            .to_string(),
        "ArtistsOff"
    );
    f.sql()
        .execute_batch(
            "CREATE TRIGGER no_write AFTER INSERT ON events BEGIN SELECT RAISE(ABORT,'full'); END;",
        )
        .unwrap();
    assert!(f.desk().submit(r.clone(), true).is_err());
    assert_eq!(f.desk().read().unwrap().stamp, r.stamp);
    f.sql().execute_batch("DROP TRIGGER no_write").unwrap();
    let mut stale = r.clone();
    stale.stamp.expected_revision -= 1;
    assert_eq!(
        f.desk().submit(stale, true).unwrap_err().to_string(),
        "Stale"
    );
    let paid = f.desk().submit(r.clone(), true).unwrap();
    let mut conflict = r.clone();
    conflict.actor = f.a;
    assert_eq!(
        f.desk().submit(conflict, true).unwrap_err().to_string(),
        "RequestConflict"
    );
    assert_eq!(f.desk().submit(r, true).unwrap()["seq"], paid["seq"]);
    f.sql().execute_batch("UPDATE events SET payload=json_set(payload,'$.record.effect.transfers[1].amount_minor',2222) WHERE seq=(SELECT MAX(seq) FROM events);").unwrap();
    assert!(f.desk().read().is_err());
    assert!(Sim::open_saved(&f.db, pack(), brain()).is_err());
}

#[test]
fn five_people_have_unique_roles_and_one_share_each() {
    let f = Fixture::new();
    let state = f.desk().read().unwrap().owner_view();
    let mut ids = vec![f.a, f.b];
    for p in state["people"].as_array().unwrap() {
        let id = p["id"].as_u64().unwrap() as u32;
        if p["can_record"] == true && !ids.contains(&id) && id != f.buyer && ids.len() < 5 {
            f.ok(f.a, json!({"kind":"invite","studio":f.studio,"member":id}));
            f.ok(id, json!({"kind":"join","studio":f.studio}));
            ids.push(id);
        }
    }
    assert_eq!(ids.len(), 5);
    let parts = [
        json!({"role":"organizer","repeats":4}),
        json!({"role":"performer","accents":[3,2,4,2,3,2,9,1]}),
        json!({"role":"author","notes":[1,2,3,5,3,5,1,0]}),
        json!({"role":"director","bpm":120}),
        json!({"role":"editor","rotate":7}),
    ];
    let mut action = f.plan(12345);
    let cast = ids
        .iter()
        .zip(&parts)
        .map(|(id, part)| json!({"member":id,"roles":[part["role"]],"bps":2000}))
        .collect::<Vec<_>>();
    action["deal"]["cast"] = json!(cast);
    let p = f.ok(f.a, action)["seq"].as_i64().unwrap();
    for (&id, part) in ids.iter().zip(&parts) {
        f.ok(
            id,
            json!({"kind":"sign","project":p,"after_exit":true,"parts":[part]}),
        );
    }
    f.at(f.slot);
    let record = f.ok(f.a, json!({"kind":"record","project":p}));
    assert_eq!(record["cost_minutes"], 225);
    f.at(f.slot + 45);
    let release = f.ok(f.buyer, json!({"kind":"release","project":p}));
    let tx = release["effect"]["transfers"].as_array().unwrap();
    assert_eq!(tx.len(), 6);
    for id in ids {
        assert_eq!(
            tx.iter()
                .filter(|t| t["member"] == id && t["amount_minor"] == 2469)
                .count(),
            1
        );
    }
}

#[test]
fn a_committed_ordinary_action_can_block_recording_without_a_life_session() {
    use aiworld_core::{
        events::Event,
        model::{Primitive, ResolvedAction},
    };
    let f = Fixture::new();
    let p = f.signed(0, true);
    let mut action = ResolvedAction::new(Primitive::Meet {
        who: f.buyer,
        place: "park".into(),
    });
    action.ok = true;
    action.minutes = 30;
    let ev = Event::ActionResolved {
        id: f.b,
        intent: "Встреча".into(),
        actions: vec![action],
    };
    let sim = Sim::open_saved(&f.db, pack(), brain()).unwrap();
    sim.store.append(sim.world.now, &ev).unwrap();
    drop(sim);
    f.at(f.slot);
    f.refuse(f.a, json!({"kind":"record","project":p}), "Busy");
}

#[test]
fn old_invitations_expire_and_non_cash_changes_have_a_fingerprint() {
    let f = Fixture::new();
    let before = f.desk().read().unwrap().world.digest();
    f.refuse(
        f.b,
        json!({"kind":"invite","studio":f.studio,"member":f.buyer}),
        "NotProducer",
    );
    f.refuse(
        f.b,
        json!({"kind":"found","title":"A\u{202e}B"}),
        "BadTitle",
    );
    f.ok(
        f.a,
        json!({"kind":"invite","studio":f.studio,"member":f.buyer}),
    );
    assert_ne!(f.desk().read().unwrap().world.digest(), before);
    f.ok(f.a, json!({"kind":"leave","studio":f.studio}));
    f.refuse(
        f.buyer,
        json!({"kind":"join","studio":f.studio}),
        "NoInvitation",
    );
    f.ok(
        f.b,
        json!({"kind":"invite","studio":f.studio,"member":f.buyer}),
    );
}
