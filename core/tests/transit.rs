//! Real SQLite stores, R6 judge, no external providers. All mutable files live in
//! directories created by these tests. Run the longer paired series separately.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, ResolvedAction},
    pack::Pack,
    sim::Sim,
    store::Store,
    time::SimTime,
    transit::{Change, KEY, Terms},
};
use anyhow::Result;
use rusqlite::Connection;
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Result<Self> {
        static N: AtomicU32 = AtomicU32::new(0);
        let path = std::env::temp_dir().join(format!(
            "aw75-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path)?;
        Ok(Self(path))
    }

    fn world(&self) -> PathBuf {
        self.0.join("world.db")
    }

    fn fresh(&self) -> Result<Sim> {
        Sim::create(&self.world(), pack()?, 4701, 5, brain())
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(db: &Path) -> Result<Sim> {
    Sim::open_saved(db, pack()?, brain())
}
fn terms() -> Terms {
    Terms {
        city: "kyiv".into(),
        percent: 100,
        days: 30,
    }
}

fn law_log(s: &Sim) -> Result<Vec<(SimTime, Change)>> {
    Ok(s.store
        .load_events()?
        .into_iter()
        .filter_map(|(t, e)| match e {
            Event::TransitV1 { change } => Some((t, change)),
            _ => None,
        })
        .collect())
}

fn locate(s: &mut Sim, id: u32, city: &str) -> Result<()> {
    s.god(
        vec![id],
        vec![
            GodOp::MoveCity {
                city: city.into(),
                district: "center".into(),
            },
            GodOp::SetCash { uah: 500000. },
            GodOp::SetCitizenship {
                country: "UA".into(),
            },
        ],
        "Controlled location, not a natural decision",
    )
}

fn action(s: &mut Sim, id: u32, p: Primitive) -> Result<ResolvedAction> {
    let a = s.act_now(id, "test", vec![p], s.world.now)?.remove(0);
    assert!(a.ok, "{}", a.note);
    Ok(a)
}

#[test]
fn actual_tickets_both_ways_relocation_and_unrelated_route() -> Result<()> {
    let f = Fixture::new()?;
    let mut a = f.fresh()?;
    let id = a
        .world
        .alive_ids()
        .into_iter()
        .find(|i| a.world.residents[i].age(a.world.now) >= 20)
        .unwrap();
    let born = a.world.residents[&id].born;
    locate(&mut a, id, "kyiv")?;
    let b_path = f.0.join("branch.db");
    a.fork(&b_path, None)?;
    let mut b = open(&b_path)?;
    b.start_transit(terms())?;
    let travel = || Primitive::Travel {
        city: "lviv".into(),
        days: 2,
    };
    let x = action(&mut a, id, travel())?;
    let y = action(&mut b, id, travel())?;
    assert_eq!((x.minutes, y.minutes), (330, 660));
    assert_eq!(x.cash_delta_for(id) - y.cash_delta_for(id), 90000);
    let relocate = || Primitive::Relocate {
        city: "lviv".into(),
    };
    for s in [&mut a, &mut b] {
        s.run_until(SimTime(3 * 1440))?;
        locate(s, id, "kyiv")?;
    }
    let x = action(&mut a, id, relocate())?;
    let y = action(&mut b, id, relocate())?;
    let expected = (45000.0 * a.pack.inflation_at(a.world.now)).round() as i64;
    assert!((x.cash_delta_for(id) - y.cash_delta_for(id) - expected).abs() <= 1);
    assert_eq!(x.minutes, y.minutes); // the moving company's work did not get slower
    drop(b);
    let mut b = open(&b_path)?;
    let resident = &b.world.residents[&id];
    assert_eq!(resident.born, born);
    assert_eq!(resident.city, "lviv");
    let t = b.world.now;
    assert_eq!(
        b.pack.route_at(&resident.city, "kyiv", t).unwrap().hours,
        11.
    );
    assert_eq!(
        b.pack.route_at(&resident.city, "warsaw", t).unwrap().hours,
        9.
    );
    assert!(b.pack.route_at("lviv", "odesa", t).is_none());
    assert_eq!(a.pack.route_at("kyiv", "lviv", t).unwrap().hours, 5.5);
    assert!(a.transit().is_none());

    // Same relocated person, same minute. Cancel only in a second copy of B;
    // the fare on the way back must return to normal after reopening.
    let cancelled_path = f.0.join("cancelled.db");
    b.fork(&cancelled_path, None)?;
    open(&cancelled_path)?.cancel_transit()?;
    let mut cancelled = open(&cancelled_path)?;
    let reverse = || Primitive::Travel {
        city: "kyiv".into(),
        days: 2,
    };
    let x = action(&mut cancelled, id, reverse())?;
    let y = action(&mut b, id, reverse())?;
    assert_eq!((x.minutes, y.minutes), (330, 660));
    let expected = (90000.0 * b.pack.inflation_at(t)).round() as i64;
    assert!((x.cash_delta_for(id) - y.cash_delta_for(id) - expected).abs() <= 1);
    assert!(b.transit().unwrap().active());
    assert_eq!(law_log(&cancelled)?[1], (t, Change::Cancel));
    Ok(())
}

#[test]
fn exact_minute_no_compounding_limits_and_end_in_empty_interval() -> Result<()> {
    let f = Fixture::new()?;
    let mut s = f.fresh()?;
    let at = SimTime(23);
    let end = at.plus_days(1);
    s.run_until(at)?;
    s.start_transit(Terms {
        days: 1,
        percent: -50,
        ..terms()
    })?;
    for (t, v) in [
        (SimTime(22), 5.5),
        (at, 2.75),
        (end.plus_minutes(-1), 2.75),
        (end, 5.5),
    ] {
        assert_eq!(s.pack.route_at("kyiv", "lviv", t).unwrap().hours, v);
    }
    assert_eq!(s.pack.route("kyiv", "lviv").unwrap().hours, 5.5);
    s.run_until(end.plus_minutes(-1))?;
    drop(s);
    let mut s = open(&f.world())?;
    assert_eq!(
        s.pack.route_at("kyiv", "lviv", s.world.now).unwrap().hours,
        2.75
    );
    s.run_until(end)?;
    assert!(s.cancel_transit().is_err());
    s.run_until(end.plus_days(3))?;
    drop(s);
    let s = open(&f.world())?;
    assert_eq!(law_log(&s)?.len(), 2);
    assert_eq!(law_log(&s)?[1], (end, Change::Expire));
    assert_eq!(
        s.pack.route_at("kyiv", "lviv", s.world.now).unwrap().hours,
        5.5
    );
    Ok(())
}

#[test]
fn bad_and_nested_rules_cannot_partially_write() -> Result<()> {
    let f = Fixture::new()?;
    let mut s = f.fresh()?;
    assert!(s.cancel_transit().is_err());
    let before = s.store.load_events()?;
    for x in [
        Terms {
            city: "other".into(),
            ..terms()
        },
        Terms {
            percent: 0,
            ..terms()
        },
        Terms {
            percent: -81,
            ..terms()
        },
        Terms {
            percent: 301,
            ..terms()
        },
        Terms { days: 0, ..terms() },
        Terms {
            days: i64::MAX,
            ..terms()
        },
    ] {
        assert!(s.start_transit(x).is_err());
    }
    assert_eq!(before, s.store.load_events()?);
    assert!(s.store.meta_get(KEY)?.is_none());
    s.start_transit(terms())?;
    assert!(s.start_transit(terms()).is_err());
    s.cancel_transit()?;
    assert!(s.start_transit(terms()).is_err());
    s.cancel_transit()?;
    assert_eq!(law_log(&s)?.len(), 2);
    Ok(())
}

#[test]
fn failed_index_write_rolls_back_cancel_and_preserves_ticket() -> Result<()> {
    let f = Fixture::new()?;
    let mut s = f.fresh()?;
    s.start_transit(terms())?;
    let c = Connection::open(f.world())?;
    c.execute_batch("CREATE TRIGGER block75 BEFORE INSERT ON meta WHEN new.key='world_transit' BEGIN SELECT RAISE(ABORT,'test'); END;")?;
    assert!(s.cancel_transit().is_err());
    assert!(s.transit().unwrap().active());
    assert_eq!(law_log(&s)?.len(), 1);
    c.execute_batch("DROP TRIGGER block75;")?;
    s.cancel_transit()?;
    drop(s);
    let mut s = open(&f.world())?;
    assert!(!s.transit().unwrap().active());
    s.run_until(SimTime(31 * 1440))?;
    assert_eq!(law_log(&s)?.len(), 2);
    Ok(())
}

#[test]
fn scheduled_expiry_and_clock_share_the_same_commit() -> Result<()> {
    let f = Fixture::new()?;
    let mut s = f.fresh()?;
    let end = s.world.now.plus_days(30);
    s.start_transit(terms())?;
    s.run_until(end.plus_minutes(-1))?;
    let before = s.store.load_events()?;
    let c = Connection::open(f.world())?;
    c.execute_batch("CREATE TRIGGER no_clock BEFORE INSERT ON meta WHEN new.key='now' BEGIN SELECT RAISE(ABORT,'test'); END;")?;
    // The engine's recovery contract requires reopening on any failed run.
    assert!(s.run_until(end).is_err());
    drop(s);
    c.execute_batch("DROP TRIGGER no_clock;")?;
    let mut s = open(&f.world())?;
    assert_eq!(s.store.load_events()?, before);
    assert_eq!(s.world.now, end.plus_minutes(-1));
    assert!(s.transit().unwrap().active());
    s.run_until(end)?;
    drop(s);
    let s = open(&f.world())?;
    assert_eq!(s.world.now, end);
    assert_eq!(law_log(&s)?[1], (end, Change::Expire));
    Ok(())
}

#[test]
fn never_silently_downgrade_a_damaged_fork() -> Result<()> {
    for sql in [
        "DELETE FROM meta WHERE key='world_transit'",
        "UPDATE meta SET value=json_set(value,'$.format',99) WHERE key='world_transit'",
        "UPDATE meta SET value=json_set(value,'$.terms.percent',75) WHERE key='world_transit'",
        "UPDATE meta SET value='43200' WHERE key='now'",
        "UPDATE events SET t=t+1 WHERE kind='transit_v1'",
        "UPDATE events SET payload=json_set(payload,'$.type','transit_v2') WHERE kind='transit_v1'",
    ] {
        let f = Fixture::new()?;
        let mut s = f.fresh()?;
        s.start_transit(terms())?;
        drop(s);
        // Match Desktop's VACUUM INTO: switching a rejected copy to WAL is a write too.
        let conn = Connection::open(f.world())?;
        conn.execute_batch("PRAGMA journal_mode=DELETE;")?;
        conn.execute_batch(sql)?;
        drop(conn);
        let bytes = fs::read(f.world())?;
        assert!(open(&f.world()).is_err(), "{sql}");
        assert_eq!(fs::read(f.world())?, bytes);
    }
    Ok(())
}

#[test]
fn forged_end_cannot_truncate_a_rule() -> Result<()> {
    let f = Fixture::new()?;
    let mut s = f.fresh()?;
    s.start_transit(terms())?;
    drop(s);
    Store::open(&f.world())?.append(
        SimTime(0),
        &Event::TransitV1 {
            change: Change::Expire,
        },
    )?;
    assert!(open(&f.world()).is_err());
    Ok(())
}

#[test]
fn stale_second_writer_cannot_cancel_twice_or_advance_old_prices() -> Result<()> {
    let f = Fixture::new()?;
    let mut first = f.fresh()?;
    first.start_transit(terms())?;
    let mut stale = open(&f.world())?;
    first.cancel_transit()?;
    let rejected = stale.cancel_transit().is_err();
    let advanced = stale.run_until(SimTime(1)).is_ok();
    assert!(
        rejected && !advanced,
        "second writer: rejected={rejected}, advanced={advanced}"
    );
    let loaded = open(&f.world())?;
    assert_eq!(loaded.world.now, SimTime(0));
    assert_eq!(law_log(&loaded)?.len(), 2);
    Ok(())
}

#[test]
fn quote_only_does_not_reroll_unrelated_offline_decisions() -> Result<()> {
    let f = Fixture::new()?;
    let mut a = Sim::create(&f.world(), pack()?, 4701, 24, brain())?;
    let cut = SimTime(7 * 1440);
    a.run_until(cut)?;
    let branch = f.0.join("copy.db");
    a.fork(&branch, None)?;
    drop(a);
    let mut a = open(&f.world())?;
    let mut b = open(&branch)?;
    b.start_transit(terms())?;
    let mut modified = 0;
    for r in a.world.residents.values() {
        let before = aiworld_core::legal::destinations(&a.pack, r, cut, 8);
        let after = aiworld_core::legal::destinations(&b.pack, r, cut, 8);
        assert_eq!(before.len(), after.len());
        for (ordinary, changed) in before.iter().zip(&after) {
            if ordinary.summary != changed.summary {
                modified += 1;
                assert_eq!(
                    changed.pre_transit_summary.as_ref(),
                    Some(&ordinary.summary)
                );
                assert!(!serde_json::to_string(changed)?.contains("pre_transit_summary"));
            }
        }
    }
    assert!(modified > 0);
    a.run_until(cut.plus_days(1))?;
    b.run_until(cut.plus_days(1))?;
    let mut events = b.store.load_events()?;
    events.retain(|(_, event)| !matches!(event, Event::TransitV1 { .. }));
    assert!(events == a.store.load_events()?);
    assert_eq!(a.world.digest(), b.world.digest());
    Ok(())
}

#[path = "../../lab/world-v6/75-worlds/series.rs"]
mod series;
