//! Real R6 snapshots; permissions refer to invented residents only.
use aiworld_core::{
    appstores::{desk, *},
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, GodOp, Work},
    pack::Pack,
    sim::Sim,
};
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
const PROD: Product = Product {
    owner: 1,
    work: 149,
};
fn data() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Fixture {
    d: PathBuf,
    p: PathBuf,
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.d);
    }
}
impl Fixture {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let d = std::env::temp_dir().join(format!(
            "r6-appstores-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&d).unwrap();
        let p = d.join("world.db");
        let s = Sim::create(&p, data(), 149002, 8, brain()).unwrap();
        let at = s.world.now;
        s.store
            .append(
                at,
                &Event::Effects {
                    id: 1,
                    cause: "explicit test fixture".into(),
                    effects: vec![(
                        1,
                        Delta::StartWork {
                            work: Work {
                                id: 149,
                                title: "Сад".into(),
                                kind: "app".into(),
                                quality: 70.,
                                months_left: 0,
                                published: Some(at),
                                income_minor: 0,
                            },
                        },
                    )],
                },
            )
            .unwrap();
        Self { d, p }
    }
    fn view(&self, actor: u32) -> Value {
        desk::view(&self.p, &data(), PROD, Some(actor)).unwrap()
    }
    fn req(&self, actor: u32, i: Intent, price: i64) -> Request {
        let v = self.view(actor);
        Request {
            actor,
            product: PROD,
            world_id: v["world_id"].as_str().unwrap().into(),
            snapshot: Some(v["snapshot"].as_str().unwrap().into()),
            now: v["now"].as_i64().unwrap(),
            revision: v["revision"].as_i64().unwrap(),
            request_id: format!("a{}", v["revision"]),
            approved_minor: price,
            intent: i,
        }
    }
    fn cmd(&self, actor: u32, i: Intent, price: i64, ok: bool) -> Value {
        let q = self.req(actor, i, price);
        let v = desk::act(&self.p, &data(), actor, q.clone(), true);
        if ok {
            v.unwrap()
        } else {
            assert!(v.is_err());
            assert_eq!(self.view(actor)["revision"], q.revision);
            Value::Null
        }
    }
    fn setup(&self, price: i64) {
        self.cmd(1, Intent::OpenShop { price_minor: price }, 0, true);
        self.cmd(
            1,
            Intent::Release {
                version: 1,
                build: Build {
                    orchard: true,
                    droid: false,
                    min_level: 1,
                    reminders: false,
                },
            },
            0,
            true,
        );
        self.cmd(
            1,
            Intent::List {
                version: 1,
                channel: Channel::AppStore,
            },
            0,
            true,
        );
        self.cmd(
            2,
            Intent::Device {
                device: Device {
                    os: Os::Orchard,
                    level: 1,
                },
            },
            0,
            true,
        );
    }
    fn ordinary(&self, ev: Event) {
        let s = Sim::open_saved(&self.p, data(), brain()).unwrap();
        s.store.append(s.world.now, &ev).unwrap();
    }
}
#[test]
fn free_license_still_unique() {
    let x = Fixture::new();
    x.setup(0);
    let before = x.view(2)["mine"]["balance_minor"].clone();
    for _ in 0..3 {
        x.cmd(2, Intent::OpenWeb {}, 0, true);
    }
    assert_eq!(x.view(2)["shop"]["known_unique_users"], 1);
    assert_eq!(x.view(2)["mine"]["balance_minor"], before);
}
#[test]
fn first_charge_needs_exact_quote_and_available_cash() {
    let x = Fixture::new();
    x.setup(5000);
    x.cmd(2, Intent::OpenWeb {}, 4999, false);
    x.ordinary(Event::God {
        targets: vec![2],
        ops: vec![GodOp::SetCash { uah: 10.0 }],
        note: "synthetic".into(),
    });
    x.cmd(2, Intent::OpenWeb {}, 5000, false);
    assert_eq!(x.view(2)["shop"]["known_unique_users"], 0);
}
#[test]
fn new_request_cannot_buy_a_license_twice() {
    let x = Fixture::new();
    x.setup(25);
    x.cmd(2, Intent::OpenWeb {}, 25, true);
    x.cmd(2, Intent::OpenWeb {}, 25, false);
    let z = x.cmd(
        2,
        Intent::Install {
            channel: Channel::AppStore,
            version: 1,
            allow_reminders: false,
        },
        0,
        true,
    );
    assert_eq!(z["paid_minor"], 0);
}
#[test]
fn remove_survives_publisher_death_without_reviving_service() {
    let x = Fixture::new();
    x.setup(0);
    x.cmd(
        2,
        Intent::Install {
            channel: Channel::AppStore,
            version: 1,
            allow_reminders: false,
        },
        0,
        true,
    );
    x.ordinary(Event::Died {
        id: 1,
        cause: "synthetic close".into(),
    });
    x.cmd(2, Intent::OpenClient {}, 0, false);
    x.cmd(2, Intent::Remove {}, 0, true);
    x.cmd(2, Intent::Remove {}, 0, false);
}
#[test]
fn exactly_one_first_writer_on_different_request_keys() {
    let x = Fixture::new();
    x.setup(125);
    let a = x.req(2, Intent::OpenWeb {}, 125);
    let mut b = a.clone();
    b.request_id = "second".into();
    let gate = std::sync::Barrier::new(2);
    let n = std::thread::scope(|t| {
        [a, b]
            .map(|r| {
                let p = &x.p;
                let g = &gate;
                t.spawn(move || {
                    let pack = data();
                    g.wait();
                    desk::act(p, &pack, 2, r, true).is_ok()
                })
            })
            .into_iter()
            .filter_map(|h| h.join().ok())
            .filter(|b| *b)
            .count()
    });
    assert_eq!(n, 1);
    assert_eq!(x.view(2)["shop"]["known_unique_users"], 1);
}
#[test]
fn wrong_product_and_out_of_order_versions_are_refused() {
    let x = Fixture::new();
    x.setup(0);
    let mut r = x.req(1, Intent::OpenShop { price_minor: 0 }, 0);
    r.product.work = 999;
    assert!(desk::act(&x.p, &data(), 1, r, true).is_err());
    x.cmd(
        1,
        Intent::Release {
            version: 3,
            build: Build {
                orchard: true,
                droid: false,
                min_level: 1,
                reminders: false,
            },
        },
        0,
        false,
    );
    x.cmd(
        1,
        Intent::List {
            channel: Channel::GooglePlay,
            version: 1,
        },
        0,
        false,
    );
}
#[test]
fn unknown_permission_and_unknown_action_are_invalid() {
    for val in [
        json!({"kind":"reminder","new_permission":true}),
        json!({"kind":"install","version":1,"channel":"app_store","allow_reminders":true,"extra":true}),
        json!({"kind":"call_external"}),
    ] {
        assert!(serde_json::from_value::<Intent>(val).is_err())
    }
}
#[test]
fn replacement_page_and_recall_do_not_leak_through_receipt_retry() {
    let x = Fixture::new();
    x.setup(15);
    x.cmd(
        1,
        Intent::PublishNote {
            text: "вчера".into(),
        },
        0,
        true,
    );
    let req = x.req(2, Intent::OpenWeb {}, 15);
    let result = desk::act(&x.p, &data(), 2, req.clone(), true).unwrap();
    assert_eq!(result["page"]["note"], "вчера");
    x.cmd(
        1,
        Intent::PublishNote {
            text: "сегодня".into(),
        },
        0,
        true,
    );
    let old = desk::act(&x.p, &data(), 2, req, true).unwrap();
    assert!(old.get("page").is_none());
    let next = x.cmd(2, Intent::OpenWeb {}, 0, true);
    assert_eq!(next["page"]["note"], "сегодня");
}
#[test]
fn old_work_estimate_cannot_be_reintroduced_after_checkout() {
    let x = Fixture::new();
    x.setup(0);
    x.ordinary(Event::WorkMonthly {
        id: 1,
        work: 149,
        finished_quality: None,
        income_minor: 100,
    });
    assert!(Sim::open_saved(&x.p, data(), brain()).is_err());
    assert!(desk::view(&x.p, &data(), PROD, None).is_err());
}
#[test]
fn synthetic_only_and_available_participant() {
    let x = Fixture::new();
    x.setup(0);
    x.ordinary(Event::Effects {
        id: 2,
        cause: "fixture away".into(),
        effects: vec![(2, Delta::Mobilize)],
    });
    x.cmd(2, Intent::OpenWeb {}, 0, false);
    let other = Fixture::new();
    let c = rusqlite::Connection::open(&other.p).unwrap();
    c.execute("UPDATE events SET payload=json_set(payload,'$.real',json('true')) WHERE kind='born' AND subject=1",[]).unwrap();
    drop(c);
    assert!(desk::view(&other.p, &data(), PROD, None).unwrap()["title"].is_null());
    assert!(desk::view(&other.p, &data(), PROD, Some(1)).is_err());
}
#[test]
fn actual_income_attributed_once_to_the_underlying_work() {
    let x = Fixture::new();
    x.setup(101);
    x.cmd(2, Intent::OpenWeb {}, 101, true);
    x.cmd(
        2,
        Intent::Install {
            channel: Channel::AppStore,
            version: 1,
            allow_reminders: false,
        },
        0,
        true,
    );
    let s = Sim::open_saved(&x.p, data(), brain()).unwrap();
    assert_eq!(
        s.world.residents[&1]
            .works
            .iter()
            .find(|w| w.id == 149)
            .unwrap()
            .income_minor,
        101
    );
}
#[test]
fn changed_continuation_at_same_path_inode_clock_and_revision_rejects_old_intent() {
    let x = Fixture::new();
    x.setup(25);
    x.ordinary(Event::Effects {
        id: 1,
        cause: "left".into(),
        effects: vec![(1, Delta::Cash { amount: 1 })],
    });
    let stale = x.req(2, Intent::OpenWeb {}, 25);
    let c = rusqlite::Connection::open(&x.p).unwrap();
    // Equivalent to restoring another legitimate branch's last ordinary row
    // via SQLite backup over the same destination file.
    let alt = Event::Effects {
        id: 1,
        cause: "right".into(),
        effects: vec![(1, Delta::Cash { amount: 2 })],
    };
    c.execute(
        "UPDATE events SET payload=?1 WHERE seq=(SELECT MAX(seq) FROM events)",
        [serde_json::to_string(&alt).unwrap()],
    )
    .unwrap();
    drop(c);
    let fresh = x.req(2, Intent::OpenWeb {}, 25);
    assert_eq!(stale.world_id, fresh.world_id);
    assert_eq!(stale.now, fresh.now);
    assert_eq!(stale.revision, fresh.revision);
    assert_ne!(stale.snapshot, fresh.snapshot);
    assert!(desk::act(&x.p, &data(), 2, stale, true).is_err());
    assert_eq!(x.view(2)["revision"], fresh.revision);
    assert!(desk::act(&x.p, &data(), 2, fresh, true).is_ok());
}
