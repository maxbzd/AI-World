use super::*;
use Action::*;
use Reason::*;
use aiworld_core::time::SimTime;
use rusqlite::Connection;
use std::{
    path::PathBuf,
    sync::atomic::{AtomicUsize, Ordering},
};

const S: &str = "address-control";
const H: &str = "club.sim";

struct Fixture(PathBuf);
impl Fixture {
    fn dir() -> Result<Self> {
        static SERIAL: AtomicUsize = AtomicUsize::new(0);
        let p = std::env::temp_dir().join(format!(
            "address100-{}-{}-{}",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::Relaxed),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)?
                .as_nanos()
        ));
        std::fs::create_dir(&p)?;
        Ok(Self(p))
    }
    fn file(&self) -> PathBuf {
        self.0.join("world.db")
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn setup() -> Result<(Fixture, Sim, u32, u32)> {
    let tmp = Fixture::dir()?;
    let mut s = Sim::create(&tmp.file(), pack()?, 100001, 16, brain())?;
    let ids: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.age(s.world.now) >= 18 && r.cash_minor > 1000)
        .map(|r| r.id)
        .take(2)
        .collect();
    let (a, b) = (ids[0], ids[1]);
    for id in [a, b] {
        let posts = s.act_now(
            id,
            "Кружок",
            vec![Primitive::Post {
                text: "Кружок".into(),
                topic: "встреча".into(),
            }],
            s.world.now,
        )?;
        ensure!(posts[0].ok);
    }
    Ok((tmp, s, a, b))
}

#[test]
fn local_only_and_canonical_names() -> Result<()> {
    let (_tmp, mut s, a, b) = setup()?;
    let before = s.world.digest();
    for raw in [
        "",
        " ",
        "external.test",
        "//x.sim",
        "https://x.sim",
        "x.sim:443",
        "x.sim?x",
        "x.sim#h",
        "a.b.sim",
        "-x.sim",
        "x-.sim",
        "x.sim.",
        "х.sim",
        "x.sim/..",
        "x.sim//",
        "x.sim/a//b",
        "x.sim/%2e",
        "x.sim/a\\b",
        "x.sim/abc\0",
        "name@x.sim",
        " x.sim",
        &format!("{}.sim", "x".repeat(64)),
        &format!("a.sim/{}", "x".repeat(49)),
    ] {
        assert_eq!(lookup(&s, S, raw)?, Resolution::Invalid, "{raw:?}");
        apply(&mut s, S, a, raw, register(1), Invalid)?;
    }
    assert_eq!(before, s.world.digest());
    apply(&mut s, S, a, "Club.SIM/", register(1), Applied)?;
    apply(&mut s, S, b, H, register(1), Conflict)?;
    apply(&mut s, S, a, "club.sim/page/ONE", bind(S, 1), Applied)?;
    assert_eq!(lookup(&s, S, H)?, Resolution::NoPage);
    assert_eq!(lookup(&s, S, "CLUB.sim/page/one")?, Resolution::NoPage);
    assert_eq!(
        link(&s, S, "CLUB.sim/page/ONE")?.address,
        "club.sim/page/ONE"
    );
    Ok(())
}

#[test]
fn transfer_is_two_sided_and_does_not_convey_content() -> Result<()> {
    let (tmp, mut s, a, b) = setup()?;
    apply(&mut s, S, a, H, register(2), Applied)?;
    apply(&mut s, S, a, H, bind(S, 1), Applied)?;
    let old = link(&s, S, H)?;
    let offer = apply(&mut s, S, a, H, Offer { recipient: b }, Applied)?;
    assert!(s.read_addresses(reader(S), |d| d.control(H))?.is_none());
    let view = s.read_addresses(access(S, b), |d| d.control(H))?.unwrap();
    assert!(!view.can_manage && view.offer_seq == Some(offer));
    apply(&mut s, S, a, H, Withdraw, Applied)?;
    apply(&mut s, S, b, H, Accept { offer_seq: offer }, Unavailable)?;
    let next = apply(&mut s, S, a, H, Offer { recipient: b }, Applied)?;
    apply(
        &mut s,
        S,
        a,
        H,
        Renew {
            days: 1,
            amount_minor: 100,
        },
        Applied,
    )?;
    apply(&mut s, S, b, H, Accept { offer_seq: next }, Unavailable)?;
    let seq = apply(&mut s, S, a, H, Offer { recipient: b }, Applied)?;
    s = restart(&tmp.file(), s)?;
    assert!(
        s.read_addresses(access("elsewhere", b), |d| d.control(H))
            .is_err()
    );
    apply(&mut s, S, b, H, Accept { offer_seq: offer }, Unavailable)?;
    apply(&mut s, S, b, H, Accept { offer_seq: seq }, Applied)?;
    assert_eq!(lookup(&s, S, H)?, Resolution::NoPage);
    apply(&mut s, S, a, H, bind(S, 1), Unavailable)?;
    apply(&mut s, S, b, H, bind(S, 1), Unavailable)?;
    apply(&mut s, S, b, H, bind(S, 2), Applied)?;
    let new = link(&s, S, H)?;
    assert_eq!(new.hops[0].domain_id, old.hops[0].domain_id);
    assert_ne!(new.hops[0].tenure_seq, old.hops[0].tenure_seq);
    assert_eq!(
        follow(&restart(&tmp.file(), s)?, S, &old)?,
        Resolution::Archived
    );
    Ok(())
}

#[test]
fn rename_and_return_keep_local_edges_without_resurrecting_pins() -> Result<()> {
    let (tmp, mut s, a, b) = setup()?;
    apply(&mut s, S, a, H, register(3), Applied)?;
    apply(&mut s, S, a, H, bind(S, 1), Applied)?;
    apply(&mut s, S, a, "club.sim/go", redirect(H), Applied)?;
    let old = link(&s, S, "club.sim/go")?;
    apply(
        &mut s,
        S,
        a,
        H,
        Move {
            to: "NEW.sim".into(),
        },
        Applied,
    )?;
    assert_eq!(lookup(&s, S, H)?, Resolution::Missing);
    assert_eq!(link(&s, S, "new.sim/go")?.destination, post(S, 1));
    apply(&mut s, S, a, "new.sim", Move { to: H.into() }, Applied)?;
    assert_eq!(follow(&s, S, &old)?, Resolution::Archived);
    apply(&mut s, S, b, "new.sim", register(1), Applied)?;
    apply(
        &mut s,
        S,
        a,
        H,
        Move {
            to: "new.sim".into(),
        },
        Conflict,
    )?;
    apply(&mut s, S, a, H, Unbind, Applied)?;
    assert_eq!(
        lookup(&restart(&tmp.file(), s)?, S, "club.sim/go")?,
        Resolution::NoPage
    );
    Ok(())
}

#[test]
fn cycles_and_hop_limit() -> Result<()> {
    let (_tmp, mut s, a, _) = setup()?;
    apply(&mut s, S, a, H, register(1), Applied)?;
    apply(&mut s, S, a, H, redirect(H), Cycle)?;
    apply(&mut s, S, a, "club.sim/A", redirect("club.sim/B"), Applied)?;
    apply(&mut s, S, a, "club.sim/B", redirect("CLUB.sim/A"), Cycle)?;
    apply(&mut s, S, a, H, bind(S, 1), Applied)?;
    let mut to = H.to_owned();
    for i in 1..=7 {
        let p = format!("club.sim/{i}");
        apply(&mut s, S, a, &p, redirect(&to), Applied)?;
        to = p;
    }
    assert_eq!(link(&s, S, &to)?.hops.len(), 8);
    apply(&mut s, S, a, "club.sim/8", redirect(&to), TooDeep)?;
    // Extending the tail later must not turn the reader into an unbounded walk.
    apply(&mut s, S, a, H, redirect("club.sim/end"), TooDeep)?;
    assert_eq!(link(&s, S, &to)?.hops.len(), 8);
    Ok(())
}

#[test]
fn host_checks_stale_session_concurrent_write_and_idempotency() -> Result<()> {
    let (tmp, mut s, a, b) = setup()?;
    let r = request(&s, S, a, H, register(2));
    for bad in [
        reader(S),
        access(S, b),
        access("other", a),
        Access::Disabled,
    ] {
        assert!(!s.address_command(bad, r.clone())?.accepted);
    }
    let mut wrong = r.clone();
    wrong.expected_minute += 1;
    assert_eq!(submit(&mut s, wrong)?.reason, Stale);
    let mut stale = open(&tmp.file())?;
    let paid = submit(&mut s, r.clone())?;
    assert_eq!(paid.amount_minor, 200);
    assert_eq!(submit(&mut stale, r.clone())?.reason, Stale);
    assert!(lookup(&stale, S, H).is_err());
    let mut s = restart(&tmp.file(), s)?;
    let before = s.world.digest();
    let retry = submit(&mut s, r.clone())?;
    assert_eq!((retry.reason, retry.event_ids), (Replayed, paid.event_ids));
    let mut different = r;
    different.action = register(1);
    assert_eq!(submit(&mut s, different)?.reason, Conflict);
    assert_eq!(before, s.world.digest());
    s.store.begin()?;
    assert!(lookup(&s, S, H).is_err());
    s.store.rollback()?;
    Ok(())
}

#[test]
fn failure_before_commit_then_retry_then_corrupt_record() -> Result<()> {
    let (tmp, mut s, a, _) = setup()?;
    let db = Connection::open(tmp.file())?;
    db.execute_batch(
        "CREATE TRIGGER stop BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'stop'); END;",
    )?;
    let r = request(&s, S, a, H, register(1));
    let old = s.world.digest();
    assert!(submit(&mut s, r.clone()).is_err());
    assert_eq!(s.world.digest(), old);
    db.execute_batch("DROP TRIGGER stop")?;
    let mut s = restart(&tmp.file(), s)?;
    assert_eq!(submit(&mut s, r)?.reason, Applied);
    drop(s);
    assert_eq!(db.execute("UPDATE events SET payload=json_set(payload,'$.record.payload_version',9) WHERE kind='address'",[])?,1);
    assert!(open(&tmp.file()).is_err());
    assert!(Sim::open(&tmp.file(), pack()?, brain()).is_err());
    Ok(())
}

#[test]
fn no_foreign_future_or_forged_sources() -> Result<()> {
    let (_tmp, mut s, a, _) = setup()?;
    apply(&mut s, S, a, H, register(1), Applied)?;
    for mut page in [
        post("other", 1),
        post(S, 2),
        post(S, 1234),
        post(S, 0),
        ObjectRef {
            kind: Kind::Page,
            site_id: Some(444),
            ..post(S, 1)
        },
        ObjectRef {
            kind: Kind::Site,
            ..post(S, 1)
        },
    ] {
        apply(&mut s, S, a, H, Bind { page: page.clone() }, Unavailable)?;
        page.version = 0;
        apply(&mut s, S, a, H, Bind { page }, Unavailable)?;
    }
    apply(&mut s, S, a, H, bind(S, 1), Applied)?;
    let Resolution::Open { mut link } =
        s.read_addresses(reader(S), |d| d.lookup(H, Some(post(S, 2))))?
    else {
        panic!()
    };
    assert_eq!(link.source, Some(post(S, 2)));
    link.destination = post(S, 2);
    assert_eq!(follow(&s, S, &link)?, Resolution::Archived);
    link.destination = post(S, 1);
    link.world_id = "other".into();
    assert_eq!(follow(&s, S, &link)?, Resolution::Unavailable);
    link.world_id = S.into();
    s.world.posts[1].at = SimTime(s.world.now.0 + 1);
    assert_eq!(follow(&s, S, &link)?, Resolution::Archived);
    assert_eq!(
        s.read_addresses(reader(S), |d| d.lookup(H, Some(post(S, 2))))?,
        Resolution::Unavailable
    );
    s.world.posts.remove(0);
    assert_eq!(lookup(&s, S, H)?, Resolution::Unavailable);
    Ok(())
}

#[test]
fn fees_are_explicit_and_cannot_overdraw() -> Result<()> {
    let (_tmp, mut s, a, _) = setup()?;
    for (days, amount_minor) in [(0, 0), (1, 0), (2, 100), (1, -100), (366, 36600)] {
        apply(&mut s, S, a, H, Register { days, amount_minor }, Invalid)?;
    }
    s.world.residents.get_mut(&a).unwrap().cash_minor = 99;
    apply(&mut s, S, a, H, register(1), InsufficientFunds)?;
    assert_eq!(s.world.residents[&a].cash_minor, 99);
    assert_eq!(lookup(&s, S, H)?, Resolution::Missing);
    Ok(())
}

#[test]
fn no_backdated_lease_after_a_later_confirmed_command() -> Result<()> {
    let (tmp, mut s, a, _) = setup()?;
    s.run_until(s.world.now.plus_days(1))?;
    apply(&mut s, S, a, H, register(1), Applied)?;
    apply(
        &mut s,
        S,
        a,
        H,
        Renew {
            days: 1,
            amount_minor: 100,
        },
        Applied,
    )?;
    let seq = s.world.journal_revision;
    drop(s);
    let c = Connection::open(tmp.file())?;
    assert_eq!(c.execute("UPDATE events SET t=10, payload=json_set(payload,'$.record.request.expected_minute',10) WHERE seq=?1",[seq])?,1);
    assert!(open(&tmp.file()).is_err(), "accepted backdated renewal");
    Ok(())
}

#[test]
fn a_fork_cannot_consume_an_original_offer() -> Result<()> {
    let (tmp, mut s, a, b) = setup()?;
    apply(&mut s, S, a, H, register(1), Applied)?;
    let offer = apply(&mut s, S, a, H, Offer { recipient: b }, Applied)?;
    let other = tmp.0.join("fork.db");
    s.fork(&other, Some(888))?;
    let mut fork = open(&other)?;
    let before = fork.world.digest();
    apply(
        &mut fork,
        "fork",
        b,
        H,
        Accept { offer_seq: offer },
        Unavailable,
    )?;
    assert!(lookup(&fork, "fork", H).is_err());
    assert_eq!(before, fork.world.digest());
    Ok(())
}

#[test]
fn editing_a_tail_must_not_break_another_domain() -> Result<()> {
    let (_tmp, mut s, a, _) = setup()?;
    apply(&mut s, S, a, H, register(2), Applied)?;
    apply(&mut s, S, a, "map.sim", register(1), Applied)?;
    apply(&mut s, S, a, H, bind(S, 1), Applied)?;
    apply(&mut s, S, a, "club.sim/day", bind(S, 1), Applied)?;
    let mut to = H.to_owned();
    for i in 1..=7 {
        let name = format!("map.sim/n{i}");
        apply(&mut s, S, a, &name, redirect(&to), Applied)?;
        to = name;
    }
    let old = link(&s, S, &to)?;
    apply(&mut s, S, a, H, redirect("club.sim/day"), TooDeep)?;
    assert_eq!(link(&s, S, &to)?, old);
    s.run_until(s.world.now.plus_days(1))?;
    apply(&mut s, S, a, H, redirect("club.sim/day"), Applied)?;
    assert_eq!(link(&s, S, H)?.hops.len(), 2);
    Ok(())
}
