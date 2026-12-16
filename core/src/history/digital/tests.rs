use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
};
use rusqlite::{Connection, params};
use std::path::{Path, PathBuf};

const WORLD: &str = "w93-control";

struct Save(PathBuf);
impl Save {
    fn new() -> Self {
        use std::sync::atomic::{AtomicUsize, Ordering};
        static ID: AtomicUsize = AtomicUsize::new(0);
        let dir = std::env::temp_dir().join(format!(
            "history93-{}-{}",
            std::process::id(),
            ID.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        Self(dir)
    }
    fn db(&self) -> PathBuf {
        self.0.join("world.db")
    }
    fn create(&self, seed: u64) -> Sim {
        Sim::create(&self.db(), pack(), seed, 12, brain()).unwrap()
    }
    fn open(&self) -> Sim {
        Sim::open_saved(&self.db(), pack(), brain()).unwrap()
    }
}
impl Drop for Save {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn host(app_id: u64) -> Admission<'static> {
    Admission {
        active_world: WORLD,
        actor: 1,
        app_id,
        version: 1,
        allowed: true,
        free_minutes: 60,
    }
}

fn command(s: &Sim, app: u64, key: &str, payload: Payload) -> Command {
    let kind = match payload {
        Payload::Install { .. } => Kind::Install,
        Payload::Permission { .. } => Kind::Permission,
        Payload::Publish { .. } => Kind::Publish,
        Payload::Action { .. } => Kind::Action,
    };
    Command {
        request_id: key.into(),
        world_id: WORLD.into(),
        actor: 1,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        kind,
        target: AppRef {
            world_id: WORLD.into(),
            kind: TargetKind::App,
            id: app,
            version: 1,
        },
        payload,
    }
}
fn install() -> Payload {
    Payload::Install { installed: true }
}
fn grant() -> Payload {
    Payload::Permission { allowed: true }
}
fn open() -> Payload {
    Payload::Action {
        action: Action::Open,
    }
}
fn transfer() -> Payload {
    Payload::Action {
        action: Action::Transfer {
            to: 2,
            amount_minor: 12345,
        },
    }
}
fn publish() -> Payload {
    Payload::Publish {
        text: "Симуляция: встреча клуба в субботу".into(),
        topic: "клуб".into(),
    }
}
fn send(s: &mut Sim, c: &Command) -> Reply {
    s.confirm_digital(&host(c.target.id), c.clone()).unwrap()
}
fn accept(s: &mut Sim, c: &Command) -> Reply {
    let before = s.world.journal_revision;
    let r = send(s, c);
    assert!(r.accepted, "{r:?}");
    assert_eq!(r.event_refs, [before + 1]);
    assert_eq!(s.world.journal_revision, before + 1);
    r
}
fn reject(s: &mut Sim, c: &Command, reason: Reason) {
    let before = (s.world.digest(), s.world.journal_revision);
    let r = send(s, c);
    assert!(!r.accepted && r.event_refs.is_empty() && r.cost_minutes == 0 && r.amount_minor == 0);
    assert_eq!(r.reason, reason);
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
}

fn enable(s: &mut Sim, app: u64) {
    for (k, p) in [("install", install()), ("grant", grant())] {
        let c = command(s, app, &format!("{k}:{app}"), p);
        accept(s, &c);
    }
}
fn advance(s: &mut Sim, minutes: i64) {
    s.run_until(SimTime(s.world.now.0 + minutes)).unwrap();
}

#[test]
fn strict_wire_and_scope() {
    let db = Save::new();
    let mut s = db.create(93001);
    let c = command(&s, 1, "install:1", install());
    let valid = serde_json::to_value(&c).unwrap();
    for f in ["/target", "/payload", ""] {
        let mut v = valid.clone();
        v.pointer_mut(f).unwrap()["secret"] = true.into();
        assert!(serde_json::from_value::<Command>(v).is_err());
    }
    for bad in [0, MAX_JSON + 1] {
        let mut other = c.clone();
        other.target.id = bad;
        reject(&mut s, &other, Reason::Invalid);
    }
    let mut other = c.clone();
    other.actor = 2;
    reject(&mut s, &other, Reason::WrongScope);
    let mut other = c.clone();
    other.target.world_id = "w-other".into();
    reject(&mut s, &other, Reason::WrongScope);
    let mut other = c.clone();
    other.kind = Kind::Action;
    reject(&mut s, &other, Reason::Invalid);
    let mut other = c.clone();
    other.request_id = "".into();
    reject(&mut s, &other, Reason::Invalid);
    let orig = accept(&mut s, &c);
    let mut other = c.clone();
    other.payload = grant();
    other.kind = Kind::Permission;
    reject(&mut s, &other, Reason::Conflict);
    assert_eq!(orig, send(&mut s, &c));
    assert_eq!(s.digital_snapshot(WORLD).revision, 14);
    assert!(
        s.digital_evidence(WORLD, 2, &c.request_id)
            .unwrap()
            .is_none()
    );
    assert!(
        s.digital_evidence("another", 1, &c.request_id)
            .unwrap()
            .is_none()
    );
    assert_eq!(s.world.journal_revision, 14);
}

#[test]
fn denial_revoke_upgrade_uninstall_and_overlap() {
    let db = Save::new();
    let mut s = db.create(93002);
    let c = command(&s, 1, "open", open());
    reject(&mut s, &c, Reason::NotInstalled);
    let c = command(&s, 1, "i", install());
    accept(&mut s, &c);
    let c = command(&s, 1, "open", open());
    reject(&mut s, &c, Reason::PermissionDenied);
    let c = command(&s, 1, "grant", grant());
    accept(&mut s, &c);
    enable(&mut s, 5);
    let c = command(&s, 1, "open", open());
    let mut h = host(1);
    h.allowed = false;
    assert_eq!(
        s.confirm_digital(&h, c.clone()).unwrap().reason,
        Reason::PermissionDenied
    );
    h.allowed = true;
    h.free_minutes = 0;
    assert_eq!(
        s.confirm_digital(&h, c.clone()).unwrap().reason,
        Reason::Busy
    );
    let orig = accept(&mut s, &c);
    let parallel = command(&s, 5, "other", open());
    reject(&mut s, &parallel, Reason::Busy);
    let revoke = command(&s, 1, "revoke", Payload::Permission { allowed: false });
    accept(&mut s, &revoke);
    advance(&mut s, 1);
    let forbidden = command(&s, 1, "again", publish());
    reject(&mut s, &forbidden, Reason::PermissionDenied);
    assert_eq!(orig, send(&mut s, &c));
    let other = command(&s, 5, "other", open());
    accept(&mut s, &other);
    let mut upgrade = command(&s, 5, "upgrade", install());
    upgrade.target.version = 2;
    reject(&mut s, &upgrade, Reason::Stale);
    let mut h = host(5);
    h.version = 2;
    assert!(s.confirm_digital(&h, upgrade).unwrap().accepted);
    assert!(!s.world.digital.installation(WORLD, 1, 5).unwrap().allowed);
    let downgrade = command(&s, 5, "downgrade", install());
    reject(&mut s, &downgrade, Reason::Stale);
    let remove = command(&s, 1, "remove", Payload::Install { installed: false });
    accept(&mut s, &remove);
    drop(s);
    let mut s = db.open();
    assert!(s.world.digital.installation(WORLD, 1, 1).is_none());
    assert_eq!(orig, send(&mut s, &c));
}

#[test]
fn stale_connection_clock_and_active_transactions() {
    let db = Save::new();
    let mut s = db.create(93002);
    let mut old = db.open();
    let c = command(&s, 1, "i", install());
    s.store.begin().unwrap();
    assert!(s.confirm_digital(&host(1), c.clone()).is_err());
    s.store.rollback().unwrap();
    let orig = accept(&mut s, &c);
    assert_eq!(orig, send(&mut old, &c));
    drop(old);
    let mut old = db.open();
    let stale = command(&s, 1, "grant", grant());
    advance(&mut s, 1);
    assert_eq!(s.world.journal_revision, old.world.journal_revision);
    reject(&mut s, &stale, Reason::Stale);
    reject(&mut old, &stale, Reason::Stale);
    drop(old);
    assert_eq!(orig, send(&mut db.open(), &c));
}

#[test]
fn copy_preserves_history_not_foreign_confirmations() {
    let db = Save::new();
    let mut s = db.create(93003);
    enable(&mut s, 1);
    let c = command(&s, 1, "open", open());
    accept(&mut s, &c);
    for seed in [None, Some(789)] {
        let other = Save::new();
        s.fork(&other.db(), seed).unwrap();
        let mut copy = other.open();
        let mut h = host(1);
        h.active_world = "w93-copy";
        assert_eq!(
            copy.confirm_digital(&h, c.clone()).unwrap().reason,
            Reason::WrongScope
        );
        assert!(
            copy.digital_evidence(h.active_world, 1, "open")
                .unwrap()
                .is_none()
        );
        let mut new = command(&copy, 1, "open", open());
        new.world_id = h.active_world.into();
        new.target.world_id = h.active_world.into();
        assert_eq!(
            copy.confirm_digital(&h, new).unwrap().reason,
            Reason::NotInstalled
        );
        assert_eq!(
            s.world.journal_revision + if seed.is_some() { 1 } else { 0 },
            copy.world.journal_revision
        );
    }
}

#[test]
fn studio_draft_does_not_leave_phantom_revision() {
    use crate::studio::Founder;
    let db = Save::new();
    let mut s = Sim::create_studio(&db.db(), pack(), 93001, 6, brain()).unwrap();
    s.store.meta_set("studio", "pending").unwrap();
    let c = command(&s, 1, "install", install());
    reject(&mut s, &c, Reason::Unavailable);
    s.cast_batch(
        crate::casting::CastBrief::Realistic,
        None,
        true,
        |_, _, _| {},
    )
    .unwrap();
    let people = s
        .world
        .residents
        .values()
        .take(5)
        .map(|r| Founder::from_resident(r, s.world.now))
        .collect();
    s.start_cast(people, &format!("{:016x}", s.world.digest()))
        .unwrap();
    assert_eq!(
        s.world.journal_revision,
        s.store.load_events().unwrap().len() as i64
    );
    let c = command(&s, 1, "install", install());
    accept(&mut s, &c);
    assert_eq!(s.world.digest(), db.open().world.digest());
}

#[test]
fn damaged_receipts_fail_closed() {
    for key in [
        "version",
        "minute",
        "actor",
        "source",
        "duplicate",
        "money",
        "subject",
        "kind",
        "future",
        "extra",
        "price",
        "body",
        "stripped",
    ] {
        let db = Save::new();
        let mut s = db.create(93001);
        enable(&mut s, 1);
        let op = if key == "body" { publish() } else { transfer() };
        let c = command(&s, 1, "action", op);
        let seq = accept(&mut s, &c).revision;
        drop(s);
        let conn = Connection::open(db.db()).unwrap();
        let json: String = conn
            .query_row("SELECT payload FROM events WHERE seq=?1", [seq], |r| {
                r.get(0)
            })
            .unwrap();
        let mut ev: serde_json::Value = serde_json::from_str(&json).unwrap();
        let effects = ev["actions"][0]["effects"].as_array_mut().unwrap();
        let record = &mut effects.last_mut().unwrap()[1]["record"];
        match key {
            "version" => record["payload_version"] = 2.into(),
            "minute" => record["command"]["expected_minute"] = 7.into(),
            "actor" => record["command"]["actor"] = 2.into(),
            "source" => record["source_refs"][0] = seq.into(),
            "duplicate" => record["command"]["request_id"] = "grant:1".into(),
            "money" => effects[1][1]["amount"] = 12344.into(),
            "subject" => {
                conn.execute("UPDATE events SET subject=2 WHERE seq=?1", [seq])
                    .unwrap();
            }
            "kind" => {
                conn.execute("UPDATE events SET kind='effects' WHERE seq=?1", [seq])
                    .unwrap();
            }
            "future" => {
                record["command"]["expected_minute"] = 1.into();
                conn.execute("UPDATE events SET t=1 WHERE seq=?1", [seq])
                    .unwrap();
            }
            "extra" => effects.push(effects.last().unwrap().clone()),
            "price" => record["cost_minutes"] = 9.into(),
            "stripped" => {
                effects.pop();
            }
            "body" => effects[0][1]["text"] = "другое".into(),
            _ => unreachable!(),
        }
        conn.execute(
            "UPDATE events SET payload=?1 WHERE seq=?2",
            params![ev.to_string(), seq],
        )
        .unwrap();
        drop(conn);
        assert!(
            Sim::open_saved(&db.db(), pack(), brain()).is_err(),
            "accepted {key}"
        );
    }
}
include!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/../lab/internet-2027/93-history/campaign.rs"
));
#[test]
fn concurrent_confirmation_restores_same_receipt_on_both_handles() {
    use std::sync::{Arc, Barrier};
    let db = Save::new();
    let mut s = db.create(93003);
    enable(&mut s, 1);
    let c = command(&s, 1, "parallel", transfer());
    let balance = s.world.residents[&1].cash_minor;
    drop(s);
    let gate = Arc::new(Barrier::new(2));
    let outcomes = std::thread::scope(|scope| {
        let run = || {
            let mut s = db.open();
            gate.wait();
            let reply = send(&mut s, &c);
            (reply, s.world.digest())
        };
        let first = scope.spawn(run);
        let second = scope.spawn(run);
        (first.join().unwrap(), second.join().unwrap())
    });
    assert_eq!(outcomes.0, outcomes.1);
    assert!(outcomes.0.0.accepted);
    let saved = db.open();
    assert_eq!(saved.world.residents[&1].cash_minor, balance - 12345);
    assert_eq!(saved.world.digest(), outcomes.0.1);
}

#[test]
fn refusal_and_cancellation_do_not_reserve_a_key_or_an_interval() {
    let db = Save::new();
    let mut s = db.create(93002);
    enable(&mut s, 1);
    let before = projection(&s);
    let too_much = command(
        &s,
        1,
        "gift",
        Payload::Action {
            action: Action::Transfer {
                to: 2,
                amount_minor: s.world.residents[&1].cash_minor + 1,
            },
        },
    );
    reject(&mut s, &too_much, Reason::InsufficientFunds);
    let c = command(&s, 1, "gift", transfer());
    let mut h = host(1);
    h.free_minutes = 9;
    assert_eq!(
        s.confirm_digital(&h, c.clone()).unwrap().reason,
        Reason::Busy
    );
    // Cancel the prospective confirmation without calling the writer.
    drop(s);
    let mut s = db.open();
    assert!(before == projection(&s));
    assert!(s.digital_evidence(WORLD, 1, "gift").unwrap().is_none());
    let r = accept(&mut s, &c);
    let mut changed = c.clone();
    changed.expected_revision += 1;
    reject(&mut s, &changed, Reason::Conflict);
    assert_eq!(r, send(&mut s, &c));
}
