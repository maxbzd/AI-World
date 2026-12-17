use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
    support::{Action::*, Tier::*, *},
    time::MIN_PER_DAY,
};
use rusqlite::Connection;
use serde_json::Value;
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

static SERIAL: AtomicU32 = AtomicU32::new(0);
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
struct Game(PathBuf);
impl Drop for Game {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(self.0.parent().unwrap());
    }
}
impl Game {
    fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "support129-{}-{}-{}",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::SeqCst),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        let g = Self(root.join("game.db"));
        let mut s = Sim::create(&g.0, pack(), 129101, 8, brain()).unwrap();
        s.god(
            vec![1, 2, 3, 4, 5, 6, 7, 8],
            vec![GodOp::SetAge { years: 30 }, GodOp::SetCash { uah: 100000. }],
            "test adults and controlled budget",
        )
        .unwrap();
        g
    }
    fn sim(&self) -> Sim {
        Sim::open_saved(&self.0, pack(), brain()).unwrap()
    }
    fn advance(&self, minutes: i64) {
        let mut s = self.sim();
        s.run_until(s.world.now.plus_minutes(minutes)).unwrap();
    }
    fn desk(&self, who: u32) -> Desk {
        Desk::open(
            &self.0,
            &pack(),
            if who == 0 {
                Access::Observer
            } else {
                Access::Player(who)
            },
        )
        .unwrap()
    }
    fn req(&self, who: u32, channel: i64, quote_minor: i64, action: Action) -> Request {
        let d = self.desk(who);
        Request {
            world_id: d.world_id().into(),
            actor: who,
            channel: (channel > 0).then_some(channel),
            expected_revision: d.revision(),
            expected_minute: d.minute(),
            request_id: format!("r{}", d.revision()),
            quote_minor,
            action,
        }
    }
    fn ok(&self, who: u32, channel: i64, quote: i64, a: Action) -> i64 {
        let r = self.req(who, channel, quote, a);
        let x = self.desk(who).send(r.clone()).unwrap();
        assert!(x.accepted, "{r:?} => {x:?}");
        assert_eq!(x.amount_minor, quote);
        assert_eq!(x.event_refs, [r.expected_revision + 1]);
        x.event_refs[0]
    }
    fn no(&self, who: u32, channel: i64, quote: i64, a: Action) -> String {
        let r = self.req(who, channel, quote, a);
        let orig = self.sim().world.digest();
        let x = self.desk(who).send(r.clone()).unwrap();
        assert!(
            !x.accepted && x.event_refs.is_empty() && x.amount_minor == 0,
            "{r:?} => {x:?}"
        );
        assert_eq!(self.sim().world.digest(), orig);
        assert_eq!(self.desk(who).revision(), r.expected_revision);
        x.reason
    }
    fn open(&self, service: Service) -> i64 {
        self.ok(
            1,
            0,
            0,
            Open {
                service,
                name: "Наш альманах".into(),
                member_minor: 101,
                patron_minor: 304,
            },
        )
    }
    fn promise(&self, c: i64, tier: Tier) -> i64 {
        self.ok(
            1,
            c,
            0,
            Promise {
                title: "Календарь".into(),
                tier,
                due_minute: self.desk(1).minute() + PERIOD - 1,
            },
        )
    }
    fn issue(&self, c: i64, id: i64) -> i64 {
        self.ok(
            1,
            c,
            0,
            Publish {
                issue: id,
                body: format!("note-{id}"),
                document: None,
            },
        )
    }
    fn view(&self, a: u32, id: i64) -> Value {
        self.desk(a).view(Some(id), 0).unwrap()
    }
    fn balance(&self, a: u32) -> i64 {
        self.sim().world.residents[&a].cash_minor
    }
    fn sql(&self) -> Connection {
        Connection::open(&self.0).unwrap()
    }
}

#[test]
fn pre_registered_full_restart_comparator() {
    for left in 1..=PERIOD {
        let c = difference(101, 304, left).unwrap();
        assert!(c > 0 && c <= 203);
        assert!(c * PERIOD >= 203 * left && (c - 1) * PERIOD < 203 * left);
    }
    assert_eq!(difference(101, 304, PERIOD / 2), Some(102));
    for args in [
        (-1, 42, 60),
        (0, i64::MAX, 1),
        (10, 10, 1),
        (0, 2, 0),
        (1, 2, PERIOD + 1),
    ] {
        assert_eq!(difference(args.0, args.1, args.2), None);
    }
}

#[test]
fn memberships_newsletter_upgrade_cancel_and_archive() {
    let g = Game::new();
    let c = g.open(Service::Substack);
    let free = g.promise(c, Free);
    let paid = g.promise(c, Member);
    let top = g.promise(c, Patron);
    let p0 = g.ok(2, c, 0, Join { tier: Free });
    let p1 = g.ok(3, c, 101, Join { tier: Member });
    let p2 = g.ok(4, c, 304, Join { tier: Patron });
    g.issue(c, free);
    g.issue(c, paid);
    assert_eq!(g.view(0, c)["archive"].as_array().unwrap().len(), 1);
    assert!(g.view(0, c).get("payments").is_none());
    assert!(!g.view(2, c).to_string().contains(&format!("note-{paid}")));
    assert_eq!(g.view(3, c)["inbox"].as_array().unwrap().len(), 2);
    assert_eq!(g.view(3, c)["payments"].as_array().unwrap().len(), 1);
    g.advance(14 * MIN_PER_DAY);
    let left = g.balance(3);
    let right = g.balance(1);
    g.no(
        3,
        c,
        304,
        Upgrade {
            period: p1,
            tier: Patron,
        },
    );
    g.ok(
        3,
        c,
        102,
        Upgrade {
            period: p1,
            tier: Patron,
        },
    );
    assert_eq!((g.balance(3), g.balance(1)), (left - 102, right + 102));
    assert_eq!(g.view(3, c)["membership"]["until"], PERIOD);
    g.ok(4, c, 0, Cancel { period: p2 });
    g.issue(c, top);
    assert_eq!(g.view(4, c)["inbox"].as_array().unwrap().len(), 3);
    assert_eq!(g.view(3, c)["inbox"].as_array().unwrap().len(), 3);
    g.ok(
        3,
        c,
        0,
        Next {
            period: p1,
            tier: Free,
        },
    );
    g.no(2, c, 0, Cancel { period: p1 });
    g.ok(2, c, 0, Cancel { period: p0 });
    g.advance(14 * MIN_PER_DAY);
    assert_eq!(g.view(4, c)["membership"]["active"], false);
    assert_eq!(g.view(4, c)["archive"].as_array().unwrap().len(), 1);
    g.no(4, c, 304, Renew { period: p2 });
    g.ok(3, c, 0, Renew { period: p1 });
    assert_eq!(g.view(3, c)["membership"]["tier"], "free");
    assert_eq!(g.view(3, c)["inbox"].as_array().unwrap().len(), 1);
    let live = g.sim();
    assert_eq!(
        live.world.digest(),
        Sim::open(&g.0, pack(), brain()).unwrap().world.digest()
    );
}

#[test]
fn original_payment_refunds_upgrades_once_without_replacing_reader() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let x = g.promise(c, Member);
    let y = g.promise(c, Patron);
    let a = g.balance(1);
    let b = g.balance(2);
    let p = g.ok(2, c, 101, Join { tier: Member });
    let u = g.ok(
        2,
        c,
        203,
        Upgrade {
            period: p,
            tier: Patron,
        },
    );
    g.issue(c, x);
    g.issue(c, y);
    assert_eq!(g.view(2, c)["archive"].as_array().unwrap().len(), 2);
    g.no(1, c, 203, Refund { payment: u });
    g.no(3, c, 304, Refund { payment: p });
    g.no(1, c, 101, Refund { payment: p });
    g.ok(1, c, 304, Refund { payment: p });
    g.no(1, c, 304, Refund { payment: p });
    assert_eq!((g.balance(1), g.balance(2)), (a, b));
    assert!(g.view(2, c)["archive"].as_array().unwrap().is_empty());
    assert!(g.view(2, c).get("inbox").is_none());
}

#[test]
fn tips_are_not_entitlements_and_insufficient_balance_is_atomic() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let other = g.open(Service::Substack);
    let i = g.promise(c, Member);
    let tip = g.ok(2, c, 1, Tip { amount_minor: 1 });
    g.issue(c, i);
    assert!(g.view(2, c)["archive"].as_array().unwrap().is_empty());
    g.no(2, other, 1, Tip { amount_minor: 1 });
    g.no(1, other, 1, Refund { payment: tip });
    g.ok(1, c, 1, Refund { payment: tip });
    g.no(2, c, 0, Tip { amount_minor: 0 });
    assert_eq!(
        g.no(
            2,
            c,
            10_000_001,
            Tip {
                amount_minor: 10_000_001
            }
        ),
        "insufficient funds"
    );
    let p = g.promise(other, Member);
    g.sim()
        .god(
            vec![2],
            vec![GodOp::SetCash { uah: 1. }],
            "one kopeck short",
        )
        .unwrap();
    assert_eq!(
        g.no(2, other, 101, Join { tier: Member }),
        "insufficient funds"
    );
    assert!(g.view(1, other)["payments"].as_array().unwrap().is_empty());
    g.issue(other, p);
    g.no(2, other, 101, Join { tier: Member });
}

#[test]
fn promise_overdue_blocks_sale_then_refund_unblocks() {
    let g = Game::new();
    let c = g.open(Service::Substack);
    let i = g.ok(
        1,
        c,
        0,
        Promise {
            title: "Обещано".into(),
            tier: Member,
            due_minute: 10,
        },
    );
    let p = g.ok(2, c, 101, Join { tier: Member });
    g.advance(10);
    g.promise(c, Member);
    assert_eq!(g.view(1, c)["payments"][0]["outstanding"][0], i);
    assert_eq!(
        g.no(3, c, 101, Join { tier: Member }),
        "unresolved obligation"
    );
    g.ok(1, c, 101, Refund { payment: p });
    g.ok(3, c, 101, Join { tier: Member });
    g.issue(c, i);
    assert!(g.view(2, c)["archive"].as_array().unwrap().is_empty());
}

#[test]
fn cancelled_delivery_ends_on_boundary_and_does_not_restart() {
    let g = Game::new();
    let c = g.open(Service::Substack);
    let i = g.promise(c, Member);
    let p = g.ok(2, c, 101, Join { tier: Member });
    g.issue(c, i);
    g.ok(2, c, 0, Cancel { period: p });
    g.no(2, c, 0, Cancel { period: p });
    g.advance(PERIOD - 1);
    assert!(g.view(2, c).to_string().contains(&format!("note-{i}")));
    g.advance(1);
    assert!(!g.view(2, c).to_string().contains(&format!("note-{i}")));
    g.no(2, c, 101, Renew { period: p });
}

#[test]
fn no_duplicate_after_lost_response_stale_desks_or_cross_world_retry() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let r = g.req(2, c, 500, Tip { amount_minor: 500 });
    let mut stale = g.desk(2);
    let first = g.desk(2).send(r.clone()).unwrap();
    assert!(first.accepted);
    assert!(stale.send(r.clone()).is_err());
    assert!(stale.view(Some(c), 0).is_err());
    let retry = g.desk(2).send(r.clone()).unwrap();
    assert_eq!(retry.reason, "replayed");
    assert_eq!(first.event_refs, retry.event_refs);
    assert_eq!(g.balance(2), 9_999_500);
    let mut changed = r.clone();
    changed.action = Tip { amount_minor: 501 };
    changed.quote_minor = 501;
    assert!(!g.desk(2).send(changed).unwrap().accepted);
    assert!(!g.desk(3).send(r.clone()).unwrap().accepted);
    assert!(!g.desk(0).send(r.clone()).unwrap().accepted);
    let h = Game::new();
    h.open(Service::Patreon);
    assert!(!h.desk(2).send(r).unwrap().accepted);
    let mut r = g.req(2, c, 100, Tip { amount_minor: 100 });
    r.expected_revision -= 1;
    assert_eq!(g.desk(2).send(r).unwrap().reason, "stale");
}

#[test]
fn revocation_removes_text_from_newsletter_and_old_view() {
    let g = Game::new();
    let c = g.open(Service::Substack);
    let i = g.promise(c, Member);
    g.ok(2, c, 101, Join { tier: Member });
    g.issue(c, i);
    let held = g.desk(2);
    assert_eq!(
        held.view(Some(c), 0).unwrap()["inbox"]
            .as_array()
            .unwrap()
            .len(),
        1
    );
    g.no(2, c, 0, Withdraw { issue: i });
    g.ok(1, c, 0, Withdraw { issue: i });
    assert!(held.view(Some(c), 0).is_err());
    for a in [0, 2, 3] {
        let v = g.view(a, c);
        assert!(v["archive"].as_array().unwrap().is_empty());
        assert!(v["calendar"].as_array().unwrap().is_empty());
    }
}

#[test]
fn same_revision_external_edit_invalidates_handle_and_replay_checks_money() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let t = g.ok(2, c, 129, Tip { amount_minor: 129 });
    let held = g.desk(2);
    g.sql().execute("UPDATE events SET payload=json_set(payload,'$.record.posting.amount_minor',130) WHERE seq=?1",[t]).unwrap();
    assert!(held.view(None, 0).is_err());
    assert!(Desk::open(&g.0, &pack(), Access::Player(2)).is_err());
    assert!(Sim::open_saved(&g.0, pack(), brain()).is_err());
    assert!(Sim::open(&g.0, pack(), brain()).is_err());
}

#[test]
fn failed_append_rolls_back_and_genuine_retry_succeeds() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let r = g.req(2, c, 100, Tip { amount_minor: 100 });
    g.sql().execute_batch("CREATE TRIGGER refuse BEFORE INSERT ON events WHEN NEW.kind='support_v1' BEGIN SELECT RAISE(ABORT,'simulated failure'); END").unwrap();
    assert!(g.desk(2).send(r.clone()).is_err());
    assert_eq!(g.balance(2), 10_000_000);
    assert_eq!(g.desk(2).revision(), r.expected_revision);
    g.sql().execute_batch("DROP TRIGGER refuse").unwrap();
    assert!(g.desk(2).send(r).unwrap().accepted);
}

#[test]
fn no_automatic_migration_or_fake_attachment() {
    let g = Game::new();
    let rev = g.desk(0).revision();
    assert!(Desk::open(&g.0, &pack(), Access::Disabled).is_err());
    assert!(
        g.desk(0).view(None, 0).unwrap()["channels"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    assert_eq!(g.desk(0).revision(), rev);
    let c = g.open(Service::Substack);
    let i = g.promise(c, Free);
    g.no(
        1,
        c,
        0,
        Publish {
            issue: i,
            body: "Закрыто".into(),
            document: Some(Document {
                world_id: g.desk(1).world_id().into(),
                id: 1,
                version: 1,
                source_seq: 1,
            }),
        },
    );
    g.no(
        1,
        c,
        0,
        Publish {
            issue: i,
            body: "".into(),
            document: None,
        },
    );
    g.no(
        2,
        c,
        0,
        Promise {
            title: "Нет".into(),
            tier: Free,
            due_minute: 24,
        },
    );
    g.no(1, c, 101, Join { tier: Member });
}

#[test]
fn renewal_does_not_reopen_old_receipts_and_downgrade_waits() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let i = g.promise(c, Patron);
    let p = g.ok(2, c, 304, Join { tier: Patron });
    g.issue(c, i);
    g.ok(
        2,
        c,
        0,
        Next {
            period: p,
            tier: Member,
        },
    );
    g.no(2, c, 101, Renew { period: p });
    assert!(g.view(2, c).to_string().contains(&format!("note-{i}")));
    g.advance(PERIOD);
    g.promise(c, Member);
    let fresh = g.ok(2, c, 101, Renew { period: p });
    g.ok(1, c, 304, Refund { payment: p });
    assert_eq!(g.view(2, c)["membership"]["period"], fresh);
    assert_eq!(g.view(2, c)["membership"]["tier"], "member");
    assert!(!g.view(2, c).to_string().contains(&format!("note-{i}")));
    g.no(2, c, 101, Renew { period: p });
    g.no(2, c, 0, Cancel { period: p });
    g.sim()
        .god(vec![1], vec![GodOp::SetCash { uah: 1. }], "cannot refund")
        .unwrap();
    assert_eq!(
        g.no(1, c, 101, Refund { payment: fresh }),
        "insufficient funds"
    );
    assert_eq!(g.view(2, c)["membership"]["active"], true);
}

#[test]
fn same_name_separate_platforms_no_phantom_top_tier() {
    let g = Game::new();
    let a = g.open(Service::Patreon);
    let b = g.open(Service::Substack);
    let i = g.promise(a, Member);
    let j = g.promise(b, Member);
    assert_eq!(
        g.no(2, a, 304, Join { tier: Patron }),
        "no eligible release"
    );
    g.ok(2, a, 101, Join { tier: Member });
    g.issue(a, i);
    g.issue(b, j);
    assert!(g.view(2, a).to_string().contains(&format!("note-{i}")));
    assert!(!g.view(2, b).to_string().contains(&format!("note-{j}")));
    assert!(g.view(2, b)["inbox"].as_array().unwrap().is_empty());
}

#[test]
fn a_release_after_expiration_cannot_satisfy_expired_membership() {
    let g = Game::new();
    let c = g.open(Service::Substack);
    let i = g.promise(c, Member);
    let p = g.ok(2, c, 101, Join { tier: Member });
    g.advance(PERIOD);
    g.issue(c, i);
    g.promise(c, Member);
    assert_eq!(g.view(1, c)["archive"][0]["late"], true);
    assert_eq!(g.view(2, c)["payments"][0]["outstanding"][0], i);
    assert!(g.view(2, c)["inbox"].as_array().unwrap().is_empty());
    assert_eq!(
        g.no(2, c, 101, Renew { period: p }),
        "unresolved obligation"
    );
    g.ok(1, c, 101, Refund { payment: p });
    g.ok(3, c, 101, Join { tier: Member });
    let after = g.view(3, c);
    assert_eq!(after["archive"][0]["issue"], i); // paid archive, no back-dated letter
    assert!(after["inbox"].as_array().unwrap().is_empty());
}

#[test]
fn forged_last_row_is_rejected_even_when_the_insert_succeeds() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    let r = g.req(2, c, 37, Tip { amount_minor: 37 });
    g.sql().execute_batch("CREATE TRIGGER rewrite AFTER INSERT ON events WHEN NEW.kind='support_v1' BEGIN UPDATE events SET payload='{}' WHERE seq=NEW.seq; END").unwrap();
    assert!(g.desk(2).send(r.clone()).is_err());
    assert_eq!(g.desk(2).revision(), r.expected_revision);
    assert_eq!(g.balance(2), 10_000_000);
    g.sql().execute_batch("DROP TRIGGER rewrite").unwrap();
    assert!(g.desk(2).send(r).unwrap().accepted);
    assert_eq!(g.balance(2), 9_999_963);
}

#[test]
fn paid_right_is_not_a_bypass_for_a_reader_who_loses_eligibility() {
    let g = Game::new();
    let c = g.open(Service::Substack);
    let i = g.promise(c, Member);
    let p = g.ok(2, c, 101, Join { tier: Member });
    let old = g.desk(2);
    g.sim()
        .god(vec![2], vec![GodOp::SetAge { years: 17 }], "age limit")
        .unwrap();
    assert!(old.view(Some(c), 0).is_err());
    assert!(g.desk(2).view(Some(c), 0).is_err());
    g.issue(c, i);
    g.no(2, c, 0, Cancel { period: p });
    g.sim()
        .god(
            vec![2],
            vec![GodOp::SetAge { years: 30 }],
            "eligibility restored",
        )
        .unwrap();
    let v = g.view(2, c);
    assert_eq!(v["archive"][0]["issue"], i);
    assert!(v["inbox"].as_array().unwrap().is_empty());
}

#[test]
fn terminal_control_or_direction_override_is_not_a_valid_label() {
    let g = Game::new();
    let c = g.open(Service::Patreon);
    for s in ["", "  \t", "\u{202e}0001", "a\u{2068}b", "\x1b[0m"] {
        g.no(
            1,
            c,
            0,
            Promise {
                title: s.into(),
                tier: Member,
                due_minute: 4,
            },
        );
    }
}
