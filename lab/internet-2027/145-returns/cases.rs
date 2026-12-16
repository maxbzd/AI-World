// Only the external order/settlement projections are fixtures here.
// joint.py repeats on the actual modules in an isolated source tree.
use Action::*;
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Tier},
    pack::Pack,
    returns::*,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::Result;
use rusqlite::Connection;
use serde_json::json;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};
const ID: &str = "fixture.145";
const ORDER: i64 = 3;

struct Dir(PathBuf);
impl Dir {
    fn new() -> Result<Self> {
        static COUNT: AtomicUsize = AtomicUsize::new(0);
        let p = std::env::temp_dir().join(format!(
            "support-{}-{}",
            std::process::id(),
            COUNT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p)?;
        Ok(Self(p))
    }
    fn db(&self) -> PathBuf {
        self.0.join("game.db")
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack(), brain())
}
struct Fixture(Facts);
impl Source for Fixture {
    fn facts(&self, _: &World, id: &str, n: i64) -> Option<Facts> {
        (id == ID && n == ORDER).then(|| self.0.clone())
    }
}
fn make() -> Result<(Dir, Sim, Fixture)> {
    let dir = Dir::new()?;
    let mut s = Sim::create_studio(&dir.db(), pack(), 145001, 10, brain())?;
    s.store.meta_set("studio", "pending")?;
    let residents = (1..=10)
        .map(|id| {
            let mut f = s.studio_random_founder(id);
            f.real = false;
            f.age = 30;
            f.city = "kyiv".into();
            f.district = "podilskyi".into();
            f.cash = 650000.;
            f.profession = None;
            f.occupation = None;
            f.wage = 0.;
            f
        })
        .collect();
    let firms = serde_json::from_value(json!({"firms":[
        {"name":"Условный магазин","kind":"manufacturing","owner":1,"capital":300000},
        {"name":"Игровая поддержка","kind":"consulting","owner":5,"capital":50000}
    ]}))?;
    s.start_scenario(residents, &format!("{:016x}", s.world.digest()), firms)?;
    s.run_until(SimTime(420))?;
    let p = &s.world.businesses[&1].products[0];
    let o = Order {
        world_id: ID.into(),
        order_id: ORDER,
        buyer: 2,
        seller: 1,
        owner: 1,
        service: 2,
        support: 5,
        transaction_id: 4,
        currency: "UAH".into(),
        amount_minor: 17345,
        fee_minor: 345,
        delivery_minor: 5000,
        delivery_seq: 5,
        deadline: 420,
        end_minute: 420,
        cancelled: false,
        lot_id: 2,
        product_id: p.id,
        category: p.category.clone(),
    };
    let fixture = Fixture(Facts {
        order: o,
        spare: true,
        refund: None,
    });
    assert_eq!(
        s.world.journal_revision,
        open(&dir.db())?.world.journal_revision
    );
    Ok((dir, s, fixture))
}
fn access(actor: u32) -> Access<'static> {
    Access::God {
        world_id: ID,
        actor,
    }
}
fn cmd(s: &Sim, actor: u32, action: Action) -> Command {
    Command {
        world_id: ID.into(),
        order_id: ORDER,
        actor,
        action,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        request_id: format!("support-{}", s.world.journal_revision),
    }
}
fn attempt(s: &mut Sim, f: &Fixture, actor: u32, a: Action, want: Reason) -> Result<()> {
    let rev = s.world.journal_revision;
    let hash = s.world.digest();
    let d = s.returns_command(access(actor), f, cmd(s, actor, a))?;
    assert_eq!(d.reason, want, "{actor} {a:?}");
    assert_eq!((d.amount_minor, d.cost_minutes), (0, 0));
    assert_eq!(d.accepted, want == Reason::Applied);
    if d.accepted {
        assert_eq!(d.event_refs, vec![rev + 1]);
        assert_eq!(s.world.journal_revision, rev + 1);
    } else {
        assert!(d.event_refs.is_empty());
        assert_eq!((s.world.digest(), s.world.journal_revision), (hash, rev));
    }
    Ok(())
}
fn apply(s: &mut Sim, f: &Fixture, actor: u32, a: Action) -> Result<()> {
    attempt(s, f, actor, a, Reason::Applied)
}
fn state(s: &Sim) -> Result<Stage> {
    Ok(s.returns_view(access(2), ORDER)?
        .unwrap()
        .history
        .last()
        .unwrap()
        .stage)
}

#[test]
fn access_roles_scope_and_old_save() -> Result<()> {
    let (d, mut s, f) = make()?;
    assert!(s.returns_view(access(2), ORDER)?.is_none());
    let c = cmd(&s, 2, File(Claim::Missing));
    for a in [
        Access::Observe,
        Access::Off,
        access(1),
        access(4),
        Access::God {
            world_id: "copy",
            actor: 2,
        },
    ] {
        assert!(!s.returns_command(a, &f, c.clone())?.accepted)
    }
    attempt(&mut s, &f, 4, File(Claim::Late), Reason::Unavailable)?;
    apply(&mut s, &f, 2, File(Claim::Missing))?;
    for a in [
        Access::Observe,
        Access::Off,
        access(4),
        Access::God {
            world_id: "copy",
            actor: 2,
        },
    ] {
        assert!(s.returns_view(a, ORDER)?.is_none())
    }
    let view = s.returns_view(access(2), ORDER)?.unwrap();
    assert_eq!(view.history.len(), 1);
    for field in [
        "request_id",
        "actor",
        "spare",
        "support",
        "buyer_id",
        "owner",
        "district",
    ] {
        assert!(!serde_json::to_string(&view)?.contains(field));
    }
    attempt(&mut s, &f, 5, Answer(Reply::Decline), Reason::WrongStage)?;
    apply(&mut s, &f, 1, Answer(Reply::Decline))?;
    apply(&mut s, &f, 2, Escalate)?;
    attempt(&mut s, &f, 1, Decide, Reason::WrongStage)?;
    apply(&mut s, &f, 5, Decide)?;
    assert_eq!(state(&s)?, Stage::Denied);
    apply(&mut s, &f, 2, Appeal(Claim::Late))?;
    apply(&mut s, &f, 5, Reconsider)?;
    assert_eq!(state(&s)?, Stage::FinalDenial);
    attempt(&mut s, &f, 2, Appeal(Claim::Late), Reason::WrongStage)?;
    let restored = open(&d.db())?;
    assert_eq!(s.world.digest(), restored.world.digest());
    assert!(restored.returns_view(Access::Off, ORDER)?.is_none());
    assert_eq!(
        s.returns_view(access(2), ORDER)?,
        restored.returns_view(access(5), ORDER)?
    );
    Ok(())
}

#[test]
fn unanswered_uses_world_minutes_appeal_uses_real_deadline() -> Result<()> {
    let (d, mut s, mut f) = make()?;
    f.0.order.deadline = 419;
    apply(&mut s, &f, 2, File(Claim::Missing))?;
    s.run_until(SimTime(479))?;
    attempt(&mut s, &f, 2, Escalate, Reason::TooSoon)?;
    s.run_until(SimTime(480))?;
    let mut s = open(&d.db())?;
    assert!(s.returns_view(access(2), ORDER)?.unwrap().overdue);
    apply(&mut s, &f, 2, Escalate)?;
    apply(&mut s, &f, 5, Decide)?;
    assert_eq!(state(&s)?, Stage::Denied);
    apply(&mut s, &f, 2, Appeal(Claim::Late))?;
    apply(&mut s, &f, 5, Reconsider)?;
    assert_eq!(state(&s)?, Stage::Due(5000));
    attempt(&mut s, &f, 5, Reconcile, Reason::Unconfirmed)?;
    Ok(())
}

#[test]
fn cancellation_is_not_a_payment() -> Result<()> {
    let (_d, mut s, mut f) = make()?;
    f.0.order.cancelled = true;
    apply(&mut s, &f, 2, File(Claim::Missing))?;
    for reply in [Reply::Partial(1), Reply::Replace] {
        attempt(&mut s, &f, 1, Answer(reply), Reason::Invalid)?;
    }
    apply(&mut s, &f, 1, Answer(Reply::AcknowledgeCancellation))?;
    assert_eq!(state(&s)?, Stage::Due(17345));
    for (scope, order, tx, n, expected) in [
        (ID, 3, 4, 17345, true),
        ("other", 3, 4, 17345, false),
        (ID, 3, 4, 17346, false),
        (ID, 3, 5, 17345, false),
        (ID, 4, 4, 17345, false),
    ] {
        assert_eq!(s.world.returns_permit(scope, order, tx, n), expected)
    }
    for (tx, seq, n) in [
        (4, i64::MAX, 17345),
        (7, 8, 17345),
        (4, s.world.journal_revision, 17345),
        (4, 8, 17343),
    ] {
        f.0.refund = Some(Receipt {
            transaction_id: tx,
            refund_seq: seq,
            total_minor: n,
        });
        attempt(&mut s, &f, 1, Reconcile, Reason::Unconfirmed)?
    }
    Ok(())
}

#[test]
fn quote_and_withdrawal_are_not_payment_or_delivery() -> Result<()> {
    let (_d, mut s, mut f) = make()?;
    apply(&mut s, &f, 2, File(Claim::Defect))?;
    for n in [0, -1, 17345, 17346, i64::MAX] {
        attempt(&mut s, &f, 1, Answer(Reply::Partial(n)), Reason::Invalid)?
    }
    let old = f.0.order.fee_minor;
    f.0.order.fee_minor = old - 1;
    attempt(&mut s, &f, 1, Answer(Reply::Partial(1)), Reason::Conflict)?;
    f.0.order.fee_minor = old;
    apply(&mut s, &f, 1, Answer(Reply::Partial(1)))?;
    assert!(!s.world.returns_permit(ID, 3, 4, 1));
    apply(&mut s, &f, 2, Withdraw)?;
    attempt(&mut s, &f, 2, Accept, Reason::WrongStage)?;
    attempt(&mut s, &f, 2, File(Claim::Defect), Reason::WrongStage)?;
    Ok(())
}

#[test]
fn reopen_after_rollback_then_lost_receipt_and_stale_writer() -> Result<()> {
    let (d, mut s, f) = make()?;
    let mut old = open(&d.db())?;
    let db = Connection::open(d.db())?;
    db.execute_batch(
        "CREATE TRIGGER fail BEFORE INSERT ON meta WHEN NEW.key='returns.v1.seal'
        BEGIN SELECT RAISE(ABORT,'injected only in test'); END;",
    )?;
    let c = cmd(&s, 2, File(Claim::Defect));
    let hash = s.world.digest();
    assert!(s.returns_command(access(2), &f, c.clone()).is_err());
    assert_eq!(s.world.digest(), hash);
    assert_eq!(open(&d.db())?.world.digest(), hash);
    db.execute_batch("DROP TRIGGER fail")?;
    let out = s.returns_command(access(2), &f, c.clone())?;
    assert_eq!(out.reason, Reason::Applied);
    assert_eq!(
        old.returns_command(access(2), &f, c.clone())?.reason,
        Reason::Stale
    );
    drop(s);
    let mut s = open(&d.db())?;
    for _ in 0..10 {
        let r = s.returns_command(access(2), &f, c.clone())?;
        assert_eq!(r.reason, Reason::Replayed);
        assert_eq!(r.event_refs, out.event_refs)
    }
    let mut forged = c;
    forged.action = Withdraw;
    assert_eq!(
        s.returns_command(access(2), &f, forged)?.reason,
        Reason::Conflict
    );
    assert_eq!(s.returns_view(access(2), ORDER)?.unwrap().history.len(), 1);
    Ok(())
}

#[test]
fn broken_journal_never_becomes_a_new_decision() -> Result<()> {
    let (d, mut s, f) = make()?;
    apply(&mut s, &f, 2, File(Claim::Missing))?;
    let db = Connection::open(d.db())?;
    for sql in [
        "UPDATE events SET subject=2 WHERE kind='returns'",
        "UPDATE events SET kind='god' WHERE kind='returns'",
        "DELETE FROM meta WHERE key='returns.v1.seal'",
        "UPDATE events SET payload=replace(payload,'missing','late') WHERE kind='returns'",
        "UPDATE events SET payload=replace(payload,'waiting','replaced') WHERE kind='returns'",
        "DELETE FROM events WHERE kind='returns'",
    ] {
        let p = d.0.join("damaged.db");
        db.execute("VACUUM INTO ?", [p.to_str().unwrap()])?;
        let tmp = Connection::open(&p)?;
        assert_eq!(tmp.execute(sql, [])?, 1);
        assert!(open(&p).is_err(), "{sql}");
        drop(tmp);
        std::fs::remove_file(p)?;
    }
    assert_eq!(s.world.digest(), open(&d.db())?.world.digest());
    Ok(())
}

fn gain(s: &mut Sim, f: &Fixture, n: usize) -> Result<()> {
    // Synthetic item for rejection tests only, not a real fulfillment.
    let ev = Event::Effects {
        id: 2,
        cause: "fixture stock".into(),
        effects: vec![
            (
                2,
                Delta::GainItem {
                    category: f.0.order.category.clone(),
                    tier: Tier::Standard,
                    valid_days: 0
                }
            );
            n
        ],
    };
    s.store.append(s.world.now, &ev)?;
    s.world.apply(s.world.now, &ev);
    Ok(())
}
#[test]
fn replacement_consent_rechecks_stock_and_does_not_guess_identity() -> Result<()> {
    let (dir, mut s, mut f) = make()?;
    apply(&mut s, &f, 2, File(Claim::Defect))?;
    attempt(&mut s, &f, 1, Answer(Reply::Replace), Reason::AmbiguousItem)?;
    gain(&mut s, &f, 1)?;
    apply(&mut s, &f, 1, Answer(Reply::Replace))?;
    attempt(&mut s, &f, 2, Accept, Reason::TooSoon)?;
    f.0.spare = false;
    attempt(&mut s, &f, 2, Accept, Reason::OutOfStock)?;
    f.0.spare = true;
    gain(&mut s, &f, 1)?;
    s.run_until(SimTime(421))?;
    attempt(&mut s, &f, 2, Accept, Reason::AmbiguousItem)?;
    assert_eq!(s.world.digest(), open(&dir.db())?.world.digest());
    Ok(())
}

#[test]
fn old_owner_cannot_release_a_new_owners_funds_or_read_the_case() -> Result<()> {
    let (_dir, mut s, mut f) = make()?;
    f.0.order.cancelled = true;
    apply(&mut s, &f, 2, File(Claim::Missing))?;
    apply(&mut s, &f, 1, Answer(Reply::AcknowledgeCancellation))?;
    assert!(s.world.returns_permit(ID, 3, 4, 17345));
    for (business, owner) in [(1, 1), (2, 5)] {
        // Counterfactual mutation of the projection only, not a transfer command.
        s.world.businesses.get_mut(&business).unwrap().owner = 4;
        assert!(!s.world.returns_permit(ID, 3, 4, 17345));
        assert!(s.returns_view(access(owner), ORDER)?.is_none());
        assert!(s.returns_view(access(4), ORDER)?.is_none());
        s.world.businesses.get_mut(&business).unwrap().owner = owner;
    }
    Ok(())
}

#[test]
fn settled_external_receipt_must_not_start_a_second_case() -> Result<()> {
    let (_dir, mut s, mut f) = make()?;
    f.0.refund = Some(Receipt {
        transaction_id: 4,
        refund_seq: 6,
        total_minor: 1,
    });
    attempt(&mut s, &f, 2, File(Claim::Missing), Reason::AlreadyRefunded)?;
    assert!(s.returns_view(access(2), ORDER)?.is_none());
    Ok(())
}

#[test]
fn stale_reader_and_concurrent_edit_do_not_produce_a_false_reply() -> Result<()> {
    let (dir, mut s, f) = make()?;
    let old = open(&dir.db())?;
    apply(&mut s, &f, 2, File(Claim::Missing))?;
    assert!(old.returns_view(access(2), ORDER).is_err());
    let db = Connection::open(dir.db())?;
    assert_eq!(
        db.execute(
            "UPDATE events SET payload=replace(payload,'missing','late') WHERE kind='returns'",
            []
        )?,
        1
    );
    assert!(s.returns_view(access(2), ORDER).is_err());
    let reply = cmd(&s, 1, Answer(Reply::Decline));
    assert!(s.returns_command(access(1), &f, reply).is_err());
    assert_eq!(
        db.query_row(
            "SELECT count(*) FROM events WHERE kind='returns'",
            [],
            |row| row.get::<_, i64>(0)
        )?,
        1
    );
    Ok(())
}
