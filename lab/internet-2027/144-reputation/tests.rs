use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, Tier},
    pack::Pack,
    reputation::*,
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
};
use anyhow::Result;
use rusqlite::Connection;
use serde_json::json;
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
    time::Instant,
};

const WORLD: &str = "test.144";
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack(), brain())
}
fn as_actor(actor: u32) -> Access<'static> {
    Access::God {
        world_id: WORLD,
        actor,
    }
}
fn viewer() -> Access<'static> {
    Access::Observe { world_id: WORLD }
}
fn seed() -> u64 {
    std::env::var("REVIEW_SEED")
        .unwrap_or("144001".into())
        .parse()
        .unwrap()
}

struct Dir(PathBuf);
impl Dir {
    fn new() -> Result<Self> {
        static COUNT: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "r6-review-{}-{}",
            std::process::id(),
            COUNT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&path)?;
        Ok(Self(path))
    }
    fn db(&self) -> PathBuf {
        self.0.join("world.db")
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn add(s: &mut Sim, seller: u32) -> Result<u32> {
    let leaf = s.pack.classify("coffee cafe").unwrap().id.clone();
    let owner = s.world.businesses[&seller].owner;
    let add = Primitive::AddProduct {
        business: seller,
        name: "Чашка · такая же".into(),
        category: leaf.clone(),
        price_uah: 0.,
        quality: 0.55,
    };
    let r = s.act_now(owner, "Позиция меню", vec![add], s.world.now)?;
    assert!(r[0].ok, "{}", r[0].note);
    Ok(s.world.businesses[&seller].products.last().unwrap().id)
}
fn setup() -> Result<(Dir, Sim)> {
    let d = Dir::new()?;
    let mut s = Sim::create_studio(&d.db(), pack(), seed(), 16, brain())?;
    s.store.meta_set("studio", "pending")?;
    let people = (1..=16)
        .map(|i| {
            let mut r = s.studio_random_founder(i);
            if i <= 10 {
                r.age = 25 + i;
                r.real = false;
                r.cash = 650000.;
                r.occupation = None;
                r.profession = None;
                r.wage = 0.;
                r.city = "kyiv".into();
                r.district = "podilskyi".into();
            }
            r
        })
        .collect();
    let firms = serde_json::from_value(json!({"firms":[
        {"owner":1,"name":"Вымышленная лавка","kind":"consulting","capital":150000},
        {"owner":3,"name":"Вымышленный киоск","kind":"consulting","capital":150000}
    ]}))?;
    s.start_scenario(people, &format!("{:016x}", s.world.digest()), firms)?;
    s.run_until(SimTime(420))?;
    let a = add(&mut s, 1)?;
    let b = add(&mut s, 2)?;
    assert_eq!(a, b);
    Ok((d, s))
}
fn buy(s: &mut Sim, buyer: u32, seller: u32) -> Result<Purchase> {
    let wallet = s.world.residents[&buyer].cash_minor;
    let till = s.world.businesses[&seller].cash_minor;
    let a = Primitive::Buy {
        category: "coffee_cafe".into(),
        tier: Tier::Standard,
        seller: Some(seller),
    };
    let result = s.act_now(buyer, "За чашкой", vec![a], s.world.now)?;
    assert!(result[0].ok, "{}", result[0].note);
    let n = result[0].price.as_ref().unwrap().minor;
    assert!(n > 0);
    assert!(result[0].effects.iter().any(|(who,d)|*who==buyer && matches!(d,Delta::Sale{business,amount_minor} if *business==seller && *amount_minor==n)));
    assert_eq!(wallet - s.world.residents[&buyer].cash_minor, n);
    assert_eq!(s.world.businesses[&seller].cash_minor - till, n);
    Ok(Purchase::Direct {
        seq: s.world.journal_revision,
        action: 0,
    })
}
fn rate(n: u8) -> Feedback {
    Feedback {
        seller_stars: n,
        product_stars: if n == 5 { 3 } else { 4 },
        topic: Topic::Service,
    }
}
fn publish(purchase: Purchase, n: u8) -> Action {
    Action::Publish {
        purchase,
        feedback: rate(n),
    }
}
fn cmd(s: &Sim, actor: u32, action: Action) -> Command {
    Command {
        actor,
        action,
        world_id: WORLD.into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        request_id: format!("rr-{}", s.world.journal_revision),
    }
}
fn send(s: &mut Sim, actor: u32, a: Action, want: Reason) -> Result<i64> {
    let rev = s.world.journal_revision;
    let before = s.world.digest();
    let cash = |s: &Sim| {
        (
            s.world.residents[&actor].cash_minor,
            s.world.businesses[&1].cash_minor,
            s.world.now.0,
        )
    };
    let prices = cash(s);
    let c = cmd(s, actor, a);
    let out = s.review_command(as_actor(actor), None, c.clone())?;
    assert_eq!(out.reason, want, "{a:?}");
    assert_eq!(out.accepted, want == Reason::Applied);
    assert_eq!((out.cost_minutes, out.amount_minor), (0, 0));
    assert_eq!(cash(s), prices);
    if out.accepted {
        assert_eq!(out.event_refs, vec![rev + 1]);
        assert_ne!(s.world.digest(), before);
        let after = s.world.digest();
        let again = s.review_command(as_actor(actor), None, c)?;
        assert_eq!(again.reason, Reason::Replayed);
        assert_eq!(again.event_refs, out.event_refs);
        assert_eq!(
            (after, rev + 1),
            (s.world.digest(), s.world.journal_revision)
        );
    } else {
        assert!(out.event_refs.is_empty());
        assert_eq!((before, rev), (s.world.digest(), s.world.journal_revision));
    }
    Ok(s.world.journal_revision)
}
fn score(s: &Sim, seller: u32) -> Result<Summary> {
    Ok(s.review_summary(viewer(), None, seller, None)?.unwrap())
}

#[test]
fn thread() -> Result<()> {
    let (d, mut s) = setup()?;
    let before = score(&s, 1)?;
    assert_eq!(before.score.mean_stars, None);
    assert_eq!(before.score.wilson_95, None);
    let p = buy(&mut s, 2, 1)?;
    let q = buy(&mut s, 2, 2)?;
    let sales = s.review_sales(as_actor(2), None)?.unwrap();
    assert!(sales.items.iter().any(|r| r.purchase == p && r.seller == 1));
    let product = sales
        .items
        .iter()
        .find(|r| r.purchase == p)
        .unwrap()
        .product;
    let at = s.world.now.0;
    let timer = Instant::now();
    send(&mut s, 3, publish(p, 5), Reason::Unavailable)?;
    send(&mut s, 2, publish(p, 0), Reason::Invalid)?;
    let review = send(&mut s, 2, publish(p, 1), Reason::Applied)?;
    let initial = score(&s, 1)?;
    let h = initial.score.wilson_95.unwrap();
    assert_eq!(h[0], 0.);
    assert!(h[1] > 0.79 && h[1] < 0.80);
    assert_eq!(score(&s, 2)?.observations, 0);
    send(&mut s, 2, publish(q, 5), Reason::Applied)?;
    assert_eq!(score(&s, 2)?.score.mean_stars, Some(5.));
    send(&mut s, 2, publish(p, 5), Reason::Duplicate)?;
    let answer = Action::Answer {
        review,
        version: review,
        reply: Reply::OfferedHelp,
    };
    send(&mut s, 3, answer, Reason::Unavailable)?;
    let answered = send(&mut s, 1, answer, Reason::Applied)?;
    assert_eq!(score(&s, 1)?.cards[0].answer, Some(Reply::OfferedHelp));
    send(
        &mut s,
        2,
        Action::Correct {
            review,
            version: review,
            feedback: rate(5),
        },
        Reason::Stale,
    )?;
    let corrected = send(
        &mut s,
        2,
        Action::Correct {
            review,
            version: answered,
            feedback: rate(5),
        },
        Reason::Applied,
    )?;
    let summary = score(&s, 1)?;
    let item = s.review_summary(viewer(), None, 1, Some(product))?.unwrap();
    assert_eq!(item.score.mean_stars, Some(3.));
    assert_eq!(
        (summary.observations, summary.score.mean_stars),
        (1, Some(5.))
    );
    assert_eq!(summary.cards[0].corrections, 1);
    assert!(summary.cards[0].answered_earlier && summary.cards[0].answer.is_none());
    let time = timer.elapsed().as_micros();
    let digest = s.world.digest();
    assert_eq!(s.world.now.0, at);
    let public = serde_json::to_string(&summary)?;
    for field in [
        "buyer",
        "actor",
        "address",
        "request_id",
        "podilskyi",
        "world_id",
        "amount_minor",
        "purchase",
        "payment",
        "order_id",
    ] {
        assert!(!public.contains(&format!("\"{field}\"")));
    }
    drop(s);
    let mut s = open(&d.db())?;
    assert_eq!(s.world.digest(), digest);
    assert_eq!(score(&s, 1)?, summary);
    let replay = s.review_sales(as_actor(2), None)?.unwrap();
    assert!(
        replay
            .items
            .iter()
            .any(|r| r.purchase == p && r.review == Some(review))
    );
    let withdrawn = send(
        &mut s,
        2,
        Action::Withdraw {
            review,
            version: corrected,
        },
        Reason::Applied,
    )?;
    assert_eq!(score(&s, 1)?.observations, 0);
    send(&mut s, 2, publish(p, 5), Reason::Duplicate)?;
    assert_eq!(score(&open(&d.db())?, 1)?.observations, 0);
    println!(
        "THREAD {}",
        json!({"seed":seed(),"purchase":p,"other":q,"seller":1,"product":product,"published":review,"answered":answered,"corrected":corrected,"withdrawn":withdrawn,"before":initial.score,"after":summary.score,"item":item.score,"digest":format!("{digest:016x}"),"workflow_us":time})
    );
    Ok(())
}

#[test]
fn repeated_buyer_noisy_complaint_different_targets() -> Result<()> {
    let (d, mut s) = setup()?;
    // Four positive buyers, one repeat buyer with five separate complaints.
    let mut first = None;
    for actor in [2, 4, 5, 6, 7, 7, 7, 7, 7] {
        let p = buy(&mut s, actor, 1)?;
        let id = send(
            &mut s,
            actor,
            publish(p, if actor == 7 { 1 } else { 5 }),
            Reason::Applied,
        )?;
        if actor == 7 {
            first.get_or_insert(id);
        }
    }
    let base = score(&s, 1)?;
    assert_eq!(
        (base.observations, base.score.buyers, base.score.positive),
        (9, 5, 4)
    );
    assert_eq!(base.cards.iter().filter(|c| c.counted).count(), 5);
    assert!(!base.score.small_sample);
    let id = first.unwrap();
    send(
        &mut s,
        7,
        Action::Correct {
            review: id,
            version: id,
            feedback: rate(5),
        },
        Reason::Applied,
    )?;
    assert_eq!(score(&s, 1)?.score, base.score);
    let after = open(&d.db())?;
    assert_eq!(after.world.digest(), s.world.digest());
    assert_eq!(score(&after, 1)?.score, base.score);
    println!(
        "NOISE {}",
        json!({"seed":seed(),"all_messages_positive":4,"all_messages":9,"confirmed":base.score,"older_edit_unchanged":true})
    );
    Ok(())
}

#[test]
fn authority_order_ambiguity_and_future() -> Result<()> {
    let (_d, mut s) = setup()?;
    let p = buy(&mut s, 2, 1)?;
    let c = cmd(&s, 2, publish(p, 4));
    for (access, want) in [
        (Access::Off, Reason::Disabled),
        (viewer(), Reason::Unavailable),
        (as_actor(1), Reason::Unavailable),
        (
            Access::God {
                world_id: "world.2",
                actor: 2,
            },
            Reason::Unavailable,
        ),
    ] {
        assert_eq!(s.review_command(access, None, c.clone())?.reason, want);
    }
    assert!(s.review_sales(viewer(), None)?.is_none());
    assert!(s.review_summary(Access::Off, None, 1, None)?.is_none());
    let seq = s.world.journal_revision;
    for x in [
        Purchase::Direct { seq, action: 1 },
        Purchase::Direct { seq: 1, action: 0 },
        Purchase::Order { order_id: seq },
    ] {
        send(&mut s, 2, publish(x, 4), Reason::Unavailable)?;
    }
    let mut injected = serde_json::to_value(&c)?;
    injected["address"] = json!("Не записывать");
    assert!(serde_json::from_value::<Command>(injected).is_err());
    let mut stale = c.clone();
    stale.expected_minute += 1;
    assert_eq!(
        s.review_command(as_actor(2), None, stale)?.reason,
        Reason::Stale
    );
    let mut invalid = c.clone();
    invalid.request_id = " ".into();
    assert_eq!(
        s.review_command(as_actor(2), None, invalid)?.reason,
        Reason::Invalid
    );
    let fake = s.act_now(
        2,
        "Будущий чек",
        vec![Primitive::Buy {
            category: "coffee_cafe".into(),
            tier: Tier::Standard,
            seller: Some(1),
        }],
        SimTime(421),
    )?;
    assert!(fake[0].ok);
    let future = Purchase::Direct {
        seq: s.world.journal_revision,
        action: 0,
    };
    send(&mut s, 3, publish(future, 5), Reason::Unavailable)?;
    send(&mut s, 2, publish(future, 5), Reason::Invalid)?;
    let id = send(&mut s, 2, publish(p, 4), Reason::Applied)?;
    assert!(
        s.review_summary(
            Access::Observe {
                world_id: "world.2"
            },
            None,
            1,
            None
        )?
        .is_none()
    );
    assert!(
        s.review_sales(
            Access::God {
                world_id: "world.2",
                actor: 2
            },
            None
        )?
        .is_none()
    );
    assert!(
        s.review_summary(viewer(), None, 1, Some(u32::MAX))?
            .is_none()
    );
    add(&mut s, 1)?;
    let ambiguous = buy(&mut s, 2, 1)?;
    send(&mut s, 2, publish(ambiguous, 1), Reason::Unavailable)?;
    assert_eq!(score(&s, 1)?.cards[0].review, id);
    let own = buy(&mut s, 3, 2)?;
    send(&mut s, 3, publish(own, 5), Reason::Unavailable)?;
    Ok(())
}

#[test]
fn boundary_and_no_artificial_rejuvenation() -> Result<()> {
    let (d, mut s) = setup()?;
    let p = buy(&mut s, 2, 1)?;
    let id = send(&mut s, 2, publish(p, 1), Reason::Applied)?;
    let end = s.world.now.0 + WINDOW_DAYS * MIN_PER_DAY;
    // Exercise the actual R6 clock, not a wall-clock override in the review.
    s.run_until(SimTime(end - 1))?;
    let old = score(&s, 1)?;
    assert_eq!(old.score.buyers, 1);
    send(
        &mut s,
        2,
        Action::Correct {
            review: id,
            version: id,
            feedback: rate(5),
        },
        Reason::Applied,
    )?;
    s.run_until(SimTime(end))?;
    let s = open(&d.db())?;
    let v = score(&s, 1)?;
    assert_eq!(
        (v.observations, v.recent_observations, v.score.buyers),
        (1, 0, 0)
    );
    assert_eq!(v.score.positive_fraction, None);
    assert!(!v.cards[0].counted);
    assert_eq!(v.cards[0].age_days, WINDOW_DAYS);
    Ok(())
}

#[test]
fn retry_after_lost_response_stale_reader_and_rollback() -> Result<()> {
    let (d, mut s) = setup()?;
    let p = buy(&mut s, 2, 1)?;
    let c = cmd(&s, 2, publish(p, 5));
    let digest = s.world.digest();
    let db = Connection::open(d.db())?;
    db.execute_batch("CREATE TRIGGER simulated_failure BEFORE INSERT ON meta WHEN NEW.key='reputation.v1.seal' BEGIN SELECT RAISE(ABORT,'test'); END;")?;
    assert!(s.review_command(as_actor(2), None, c.clone()).is_err());
    assert_eq!(digest, s.world.digest());
    assert_eq!(digest, open(&d.db())?.world.digest());
    db.execute_batch("DROP TRIGGER simulated_failure")?;
    let mut stale = open(&d.db())?;
    let first = s.review_command(as_actor(2), None, c.clone())?;
    assert_eq!(first.reason, Reason::Applied);
    assert!(stale.review_summary(viewer(), None, 1, None).is_err());
    assert_eq!(
        stale.review_command(as_actor(2), None, c.clone())?.reason,
        Reason::Stale
    );
    drop(s);
    let mut s = open(&d.db())?;
    let replay = s.review_command(as_actor(2), None, c.clone())?;
    assert_eq!(
        (replay.reason, replay.event_refs),
        (Reason::Replayed, first.event_refs)
    );
    let mut changed = c.clone();
    changed.action = publish(p, 1);
    assert_eq!(
        s.review_command(as_actor(2), None, changed)?.reason,
        Reason::Conflict
    );
    assert_eq!(score(&s, 1)?.observations, 1);
    Ok(())
}

#[test]
fn live_and_saved_index_or_payload_change_is_not_silent() -> Result<()> {
    for sql in [
        "UPDATE events SET subject=2 WHERE kind='reputation'",
        "UPDATE events SET kind='god' WHERE kind='reputation'",
        "UPDATE events SET payload=replace(payload,'\"seller_stars\":5','\"seller_stars\":1') WHERE kind='reputation'",
        "DELETE FROM meta WHERE key='reputation.v1.seal'",
        "UPDATE events SET payload=payload||' ' WHERE seq=(SELECT MAX(seq) FROM events WHERE kind='action_resolved')",
    ] {
        let (d, mut s) = setup()?;
        let p = buy(&mut s, 2, 1)?;
        send(&mut s, 2, publish(p, 5), Reason::Applied)?;
        let db = Connection::open(d.db())?;
        assert_eq!(db.execute(sql, [])?, 1);
        assert!(score(&s, 1).is_err(), "{sql}");
        assert!(open(&d.db()).is_err(), "{sql}");
        assert!(Sim::open(&d.db(), pack(), brain()).is_err(), "{sql}");
    }
    Ok(())
}

#[test]
fn old_world_and_terminal_fixture() -> Result<()> {
    if let Ok(path) = std::env::var("REVIEW_LEGACY") {
        let mut s = open(Path::new(&path))?;
        assert_eq!(s.world.now, SimTime(10080));
        assert!(s.review_sales(viewer(), None)?.is_none());
        let before = s.world.digest();
        let c = cmd(&s, 2, publish(Purchase::Direct { seq: 1, action: 0 }, 5));
        assert_eq!(
            s.review_command(Access::Off, None, c)?.reason,
            Reason::Disabled
        );
        assert_eq!(s.world.digest(), before);
    }
    let (d, mut s) = setup()?;
    let p = buy(&mut s, 2, 1)?;
    assert!(
        s.review_sales(as_actor(2), None)?
            .unwrap()
            .items
            .iter()
            .any(|i| i.purchase == p)
    );
    drop(s);
    if let Ok(path) = std::env::var("REVIEW_TERMINAL_COPY") {
        assert!(!Path::new(&path).exists());
        std::fs::copy(d.db(), path)?;
    }
    Ok(())
}

#[test]
fn visible_cards_are_bounded_not_the_aggregate() -> Result<()> {
    let (d, mut s) = setup()?;
    let first = buy(&mut s, 4, 1)?;
    send(&mut s, 4, publish(first, 5), Reason::Applied)?;
    for _ in 0..21 {
        let p = buy(&mut s, 2, 1)?;
        send(&mut s, 2, publish(p, 2), Reason::Applied)?;
    }
    let start = Instant::now();
    let summary = score(&s, 1)?;
    let elapsed = start.elapsed().as_micros();
    assert_eq!(
        (
            summary.observations,
            summary.cards.len(),
            summary.score.buyers
        ),
        (22, 20, 2)
    );
    assert_eq!(summary.score.mean_stars, Some(3.5));
    assert_eq!(summary.cards.iter().filter(|c| c.counted).count(), 1);
    assert_eq!(score(&open(&d.db())?, 1)?, summary);
    println!(
        "BOUND {}",
        json!({"seed":seed(),"summary_us":elapsed,"visible":summary.cards.len(),
        "observations":summary.observations,"buyers":summary.score.buyers})
    );
    Ok(())
}

#[test]
fn duplicate_writer_from_different_save_never_credits_a_matching_seq() -> Result<()> {
    let (dir, mut s) = setup()?;
    let p = buy(&mut s, 2, 1)?;
    let c = cmd(&s, 2, publish(p, 5));
    let copy = dir.0.join("copy.db");
    s.fork(&copy, None)?;
    let mut other = open(&copy)?;
    let scope = Access::God {
        world_id: "copy.144",
        actor: 2,
    };
    let before = other.world.digest();
    assert_eq!(
        other.review_command(scope, None, c.clone())?.reason,
        Reason::Unavailable
    );
    assert_eq!(before, other.world.digest());
    assert_eq!(
        s.review_command(as_actor(2), None, c)?.reason,
        Reason::Applied
    );
    let mut opinion = cmd(&other, 2, publish(p, 1));
    opinion.world_id = "copy.144".into();
    assert!(other.review_command(scope, None, opinion)?.accepted);
    assert_eq!(
        other
            .review_summary(scope, None, 1, None)?
            .unwrap()
            .score
            .mean_stars,
        Some(1.)
    );
    assert!(other.review_summary(viewer(), None, 1, None)?.is_none());
    assert_eq!(score(&s, 1)?.score.mean_stars, Some(5.));
    Ok(())
}
