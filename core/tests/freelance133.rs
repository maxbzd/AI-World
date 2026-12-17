//! All actor, time and money checks cross the R6 SQLite boundary.
use aiworld_core::{
    freelance::{Action::*, *},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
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
        atomic::{AtomicU64, Ordering},
    },
};

static N: AtomicU64 = AtomicU64::new(0);
fn next() -> u64 {
    N.fetch_add(1, Ordering::SeqCst)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
const EVENING: i64 = 1200;
const PRICE: i64 = 12345;
const RIGHT: [u32; 4] = [400, 200, 200, 200];
const WRONG: [u32; 4] = [250; 4];
struct Db(PathBuf);
impl Drop for Db {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
impl Db {
    fn new() -> Self {
        let d = Self(std::env::temp_dir().join(format!(
            "aiworld133-{}-{}",
            std::process::id(),
            next()
        )));
        std::fs::create_dir(&d.0).unwrap();
        let mut s = Sim::create(&d.path(), pack(), 133001, 16, brain()).unwrap();
        s.run_until(SimTime(EVENING)).unwrap();
        d
    }
    fn path(&self) -> PathBuf {
        self.0.join("game.db")
    }
    fn sim(&self) -> Sim {
        Sim::open_saved(&self.path(), pack(), brain()).unwrap()
    }
    fn db(&self) -> Connection {
        Connection::open(self.path()).unwrap()
    }
    fn read(&self, id: u32) -> Value {
        view(&self.path(), id, None).unwrap()
    }
    fn actors(&self) -> [u32; 4] {
        let mut ids: Vec<_> = (1..=16)
            .filter_map(|id| {
                let v = view(&self.path(), id, None).ok()?;
                (v["cash_minor"].as_i64()? >= PRICE && v["free_now"] == true)
                    .then_some((v["skill"].as_u64()?, id))
            })
            .collect();
        ids.sort();
        assert!(ids.len() >= 4);
        [ids[1].1, ids.last().unwrap().1, ids[0].1, ids[2].1]
    }
    fn req(&self, actor: u32, action: Action) -> Command {
        let v = self.read(actor);
        Command {
            actor,
            world_id: v["world_id"].as_str().unwrap().into(),
            request_id: format!("test:{}", next()),
            expected_revision: v["revision"].as_i64().unwrap(),
            expected_minute: v["now_minute"].as_i64().unwrap(),
            expected_state: v["state"].as_str().unwrap().into(),
            action,
        }
    }
    fn send(&self, id: u32, action: Action) -> Outcome {
        command(&self.path(), id, self.req(id, action))
            .unwrap_or_else(|e| panic!("{id} {action:?}: {e}"))
    }
    fn fails(&self, id: u32, action: Action, why: &str) {
        let before = self.read(id);
        let e = command(&self.path(), id, self.req(id, action)).unwrap_err();
        assert_eq!(e.to_string(), why, "{action:?}");
        assert_eq!(before, self.read(id));
    }
    fn advance(&self, n: i64) {
        let mut s = self.sim();
        s.run_until(s.world.now.plus_minutes(n)).unwrap();
    }
    fn tomorrow(&self, id: u32) {
        let t = self.sim().world.now;
        self.advance(1440 + EVENING - t.minute_of_day());
        for _ in 0..7 {
            if self.read(id)["free_now"] == true {
                return;
            }
            self.advance(1440);
        }
        panic!("worker {id} unavailable all week");
    }
    fn start(&self, b: u32, w: u32, s: u32) -> i64 {
        let order = self.send(b, Open { terms: terms(s) }).revision;
        self.send(
            w,
            Offer {
                order,
                price_minor: PRICE,
            },
        );
        self.send(b, Select { order, worker: w });
        order
    }
    fn preview(&self, b: u32, w: u32, order: i64) {
        self.fails(
            w,
            Outline {
                order,
                weights: [1; 4],
            },
            "wrong_outline",
        );
        assert_eq!(
            self.send(
                w,
                Outline {
                    order,
                    weights: [2, 1, 1, 1]
                }
            )
            .cost_minutes,
            30
        );
        self.fails(
            b,
            Approve {
                order,
                advance: true,
            },
            "in_progress",
        );
        assert!(self.read(b)["orders"][0]["outline"].is_null());
        self.advance(30);
    }
    fn bad_submission(&self, b: u32, w: u32, s: u32) -> i64 {
        let order = self.start(b, w, s);
        self.preview(b, w, order);
        self.send(
            b,
            Approve {
                order,
                advance: false,
            },
        );
        self.fails(
            w,
            Submit {
                order,
                for_order: order,
                weekly_uah: RIGHT,
            },
            "busy",
        );
        self.tomorrow(w);
        self.fails(
            w,
            Submit {
                order,
                for_order: order + 1,
                weekly_uah: RIGHT,
            },
            "wrong_document",
        );
        assert_eq!(
            self.send(
                w,
                Submit {
                    order,
                    for_order: order,
                    weekly_uah: WRONG
                }
            )
            .cost_minutes,
            45
        );
        self.fails(b, Accept { order }, "in_progress");
        self.advance(45);
        self.fails(b, Accept { order }, "requirements");
        order
    }
    fn cash(&self, ids: [u32; 3]) -> [i64; 3] {
        let s = self.sim();
        ids.map(|id| s.world.residents[&id].cash_minor)
    }
}
fn terms(service: u32) -> Terms {
    Terms {
        brief: Brief {
            reserve_uah: 1000,
            split: Split::DoubleFirst,
            min_skill: 0,
        },
        service,
        price_minor: PRICE,
        days: 21,
    }
}

#[test]
fn actual_requirements_not_format_or_sum() {
    let d = terms(1).brief;
    let e = Brief {
        split: Split::Equal,
        ..d
    };
    assert_eq!(d.inspect(RIGHT), Verdict::Matches);
    assert_eq!(d.inspect(WRONG), Verdict::Allocation);
    assert_eq!(e.inspect(RIGHT), Verdict::Allocation);
    assert_eq!(e.inspect(WRONG), Verdict::Matches);
    assert_eq!(d.inspect([u32::MAX; 4]), Verdict::Total);
    assert_eq!(d.inspect([99, 301, 300, 300]), Verdict::BelowMinimum);
    for n in [0, 499, 501, u32::MAX] {
        assert!(
            Brief {
                reserve_uah: n,
                ..d
            }
            .validate()
            .is_err()
        );
    }
    for i in 1..4 {
        let mut permuted = RIGHT;
        permuted.swap(0, i);
        assert_eq!(d.inspect(permuted), Verdict::Allocation);
    }
    assert!(
        serde_json::from_value::<Action>(json!({"op":"accept","order":1,"transfer":4})).is_err()
    );
}

#[test]
fn competing_bids_private_selection_withdrawal_skill_and_refusal() {
    let d = Db::new();
    let [b, w, l, s] = d.actors();
    let mut scope = terms(s);
    let skill = d.read(w)["skill"].as_u64().unwrap() as u8;
    scope.brief.min_skill = skill;
    let order = d.send(b, Open { terms: scope }).revision;
    d.fails(
        l,
        Offer {
            order,
            price_minor: 300,
        },
        "skill",
    );
    d.send(b, Cancel { order });
    let money = d.cash([b, w, s]);
    let order = d.send(b, Open { terms: terms(s) }).revision;
    d.fails(
        s,
        Offer {
            order,
            price_minor: 300,
        },
        "wrong_role",
    );
    d.fails(
        w,
        Offer {
            order,
            price_minor: PRICE + 1,
        },
        "price_or_limit",
    );
    d.send(
        l,
        Offer {
            order,
            price_minor: 2000,
        },
    );
    d.send(
        w,
        Offer {
            order,
            price_minor: 12000,
        },
    );
    let v = d.read(b);
    assert_eq!(v["orders"][0]["candidates"][0]["worker"], w);
    assert_eq!(v["orders"][0]["candidates"][1]["worker"], l);
    assert_eq!(
        d.read(l)["orders"][0]["offers"].as_object().unwrap().len(),
        1
    );
    assert_eq!(d.read(s)["orders"][0]["offers"], json!({}));
    d.send(l, Withdraw { order });
    d.fails(b, Select { order, worker: l }, "no_offer");
    d.send(b, Select { order, worker: w });
    assert_eq!(d.read(w)["orders"][0]["terms"]["price_minor"], 12000);
    assert_eq!(d.read(l)["orders"], json!([]));
    d.fails(l, Cancel { order }, "unavailable");
    d.preview(b, w, order);
    d.send(b, Cancel { order });
    d.fails(
        b,
        Review { order, stars: 5 },
        "wrong_role_stage_or_deadline",
    );
    assert_eq!(money, d.cash([b, w, s]));
}

#[test]
fn correction_and_concurrent_acceptance_pay_once_after_restart() {
    let d = Db::new();
    let [b, w, _, s] = d.actors();
    let order = d.bad_submission(b, w, s);
    d.send(b, Revise { order });
    d.tomorrow(w);
    d.fails(
        w,
        Submit {
            order,
            for_order: order,
            weekly_uah: WRONG,
        },
        "unchanged",
    );
    assert_eq!(
        d.send(
            w,
            Submit {
                order,
                for_order: order,
                weekly_uah: RIGHT
            }
        )
        .cost_minutes,
        30
    );
    d.advance(30);
    let ids = [b, w, s];
    let [buyer, seller, fee] = d.cash(ids);
    let c = d.req(b, Accept { order });
    let barrier = Arc::new(Barrier::new(2));
    let threads = [0, 1].map(|_| {
        let path = d.path();
        let gate = barrier.clone();
        let c = c.clone();
        std::thread::spawn(move || {
            gate.wait();
            command(&path, b, c).unwrap()
        })
    });
    let mut outs = threads.map(|h| h.join().unwrap());
    outs.sort_by_key(|out| out.transfer.is_none());
    assert_eq!(outs[0].event_refs, outs[1].event_refs);
    assert_eq!(outs[0].transfer.as_ref().unwrap().fee_minor, 345);
    assert_eq!(outs[1].reason, "already_recorded");
    assert_eq!(outs[1].transfer, None);
    assert_eq!(d.cash(ids), [buyer - 12345, seller + 12000, fee + 345]);
    let old = d.read(w)["score"].as_i64().unwrap();
    d.send(b, Review { order, stars: 5 });
    assert_eq!(d.read(w)["score"], old + 60);
    d.fails(b, Review { order, stars: 4 }, "invalid_review");
    let mut tampered = c.clone();
    tampered.action = Cancel { order };
    assert_eq!(
        command(&d.path(), b, tampered).unwrap_err().to_string(),
        "request_reused"
    );
    for _ in 0..12 {
        assert_eq!(
            command(&d.path(), b, c.clone()).unwrap().event_refs,
            outs[0].event_refs
        );
    }
    d.fails(b, Accept { order }, "wrong_role_stage_or_deadline");
    assert_eq!(d.cash(ids), [buyer - 12345, seller + 12000, fee + 345]);
}

#[test]
fn partial_award_is_not_a_full_sale_and_can_fail_atomically() {
    let d = Db::new();
    let [b, w, _, s] = d.actors();
    let order = d.bad_submission(b, w, s);
    d.send(w, Dispute { order });
    d.sim()
        .god(vec![b], vec![GodOp::SetCash { uah: 0. }], "контроль")
        .unwrap();
    d.fails(w, Resolve { order }, "funds");
    d.sim()
        .god(vec![b], vec![GodOp::SetCash { uah: 1000. }], "контроль")
        .unwrap();
    let c = d.req(w, Resolve { order });
    let ids = [b, w, s];
    let [buyer, seller, fee] = d.cash(ids);
    d.db().execute_batch("CREATE TRIGGER stop BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'disk failure'); END;").unwrap();
    assert!(command(&d.path(), w, c.clone()).is_err());
    assert_eq!(d.cash(ids), [buyer, seller, fee]);
    d.db().execute_batch("DROP TRIGGER stop;").unwrap();
    command(&d.path(), w, c).unwrap();
    assert_eq!(d.cash(ids), [buyer - 6172, seller + 6000, fee + 172]);
    assert_eq!(d.read(b)["orders"][0]["stage"], "partial");
    d.fails(b, Accept { order }, "wrong_role_stage_or_deadline");
}

#[test]
fn listing_and_advance_settle_only_remaining_amount_even_in_dispute() {
    let d = Db::new();
    let [b, w, l, s] = d.actors();
    let package = d.send(w, List { terms: terms(s) }).revision;
    d.fails(w, Hire { package }, "wrong_role");
    let order = d.send(b, Hire { package }).revision;
    d.send(w, Unlist { package });
    d.fails(l, Hire { package }, "unavailable");
    d.preview(b, w, order);
    let t = d
        .send(
            b,
            Approve {
                order,
                advance: true,
            },
        )
        .transfer
        .unwrap();
    assert_eq!((t.gross_minor, t.fee_minor), (3086, 0));
    d.fails(w, Cancel { order }, "wrong_role_stage_or_deadline");
    d.tomorrow(w);
    d.send(
        w,
        Submit {
            order,
            for_order: order,
            weekly_uah: RIGHT,
        },
    );
    d.advance(45);
    d.send(b, Dispute { order });
    let t = d.send(w, Resolve { order }).transfer.unwrap();
    assert_eq!((t.gross_minor, t.fee_minor), (9259, 345));
    assert_eq!(d.read(b)["orders"][0]["stage"], "complete");
}

#[test]
fn snapshot_revision_minute_actor_and_file_binding_are_independent() {
    let d = Db::new();
    let [b, w, _, s] = d.actors();
    let other = Db::new();
    let c = d.req(b, Open { terms: terms(s) });
    assert!(command(&other.path(), b, c.clone()).is_err());
    assert!(command(&d.path(), w, c.clone()).is_err());
    for which in 0..3 {
        let mut bad = c.clone();
        match which {
            0 => bad.expected_revision -= 1,
            1 => bad.expected_minute -= 1,
            _ => bad.expected_state = "000".into(),
        }
        assert!(command(&d.path(), b, bad).is_err());
    }
    let rival = d.req(b, Open { terms: terms(s) });
    command(&d.path(), b, c).unwrap();
    assert!(command(&d.path(), b, rival).is_err());
    assert_eq!(other.read(b)["orders"], json!([]));
}

#[test]
fn receipts_cannot_be_repriced_or_relabelled() {
    let d = Db::new();
    let [b, w, _, s] = d.actors();
    let order = d.bad_submission(b, w, s);
    d.send(b, Dispute { order });
    let seq = d.send(w, Resolve { order }).revision;
    let db = d.db();
    let original: String = db
        .query_row("SELECT payload FROM events WHERE seq=?", [seq], |row| {
            row.get(0)
        })
        .unwrap();
    for (path, value) in [
        ("transfer.fee_minor", json!(0)),
        ("transfer.worker", json!(s)),
        ("transfer.gross_minor", json!(12345)),
        ("version", json!(2)),
        ("command.actor", json!(s)),
        ("cost_minutes", json!(12)),
        ("command.request_id", json!("other")),
        ("command.action.order", json!(seq)),
    ] {
        let mut bad: Value = serde_json::from_str(&original).unwrap();
        let mut cursor = &mut bad["record"];
        for field in path.split('.') {
            cursor = &mut cursor[field];
        }
        *cursor = value;
        db.execute(
            "UPDATE events SET payload=? WHERE seq=?",
            rusqlite::params![bad.to_string(), seq],
        )
        .unwrap();
        assert!(view(&d.path(), b, None).is_err(), "{path}");
        assert!(
            Sim::open_saved(&d.path(), pack(), brain()).is_err(),
            "{path}"
        );
        assert!(Sim::open(&d.path(), pack(), brain()).is_err(), "{path}");
    }
    db.execute(
        "UPDATE events SET payload=?,subject=1 WHERE seq=?",
        rusqlite::params![original, seq],
    )
    .unwrap();
    assert!(view(&d.path(), b, None).is_err());
}

#[test]
fn an_offer_cannot_probe_cash_but_select_rechecks_it() {
    let d = Db::new();
    let [b, w, _, s] = d.actors();
    let order = d.send(b, Open { terms: terms(s) }).revision;
    d.sim()
        .god(vec![b], vec![GodOp::SetCash { uah: 0. }], "контроль")
        .unwrap();
    d.send(
        w,
        Offer {
            order,
            price_minor: PRICE,
        },
    );
    d.fails(b, Select { order, worker: w }, "funds");
}

#[test]
fn an_after_trigger_cannot_silently_remove_the_new_receipt() {
    let d = Db::new();
    let [b, _, _, s] = d.actors();
    d.db().execute_batch("CREATE TRIGGER tamper AFTER INSERT ON events BEGIN DELETE FROM events WHERE seq=NEW.seq; END;").unwrap();
    d.fails(b, Open { terms: terms(s) }, "write_mismatch");
}

#[test]
fn private_header_must_match_the_event_payload_in_all_replay_paths() {
    let d = Db::new();
    let [b, _, _, s] = d.actors();
    let id = d.send(b, Open { terms: terms(s) }).revision;
    for sql in [
        "UPDATE events SET subject=12 WHERE seq=?",
        "UPDATE events SET subject=NULL,kind='god' WHERE seq=?",
    ] {
        d.db().execute(sql, [id]).unwrap();
        assert!(view(&d.path(), b, None).is_err());
        assert!(Sim::open_saved(&d.path(), pack(), brain()).is_err());
        assert!(Sim::open(&d.path(), pack(), brain()).is_err());
    }
}
