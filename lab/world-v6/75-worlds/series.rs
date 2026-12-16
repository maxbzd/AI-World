//! Matched unmodified / affected worlds. This is not the Desktop smoke test.
use super::*;
use aiworld_core::world::World;
use rusqlite::OpenFlags;
use serde_json::{Value, json};

type Row = (i64, i64, String, Option<u32>, String);

fn journal(path: &Path) -> Result<Vec<Row>> {
    let c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut stmt = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let rows = stmt.query_map([], |r| {
        Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?))
    })?;
    Ok(rows.collect::<rusqlite::Result<Vec<_>>>()?)
}

fn snapshot(s: &Sim) -> Result<Value> {
    Ok(json!({
        "time":s.world.now,"digest":format!("{:016x}",s.world.digest()),"rule":s.transit(),
        "cash":s.world.residents.values().map(|r|r.cash_minor).sum::<i64>(),
        "events":s.store.event_counts()?.iter().map(|(_,n)|n).sum::<i64>(),
        "cached":s.store.llm_call_count()?,
    }))
}

fn journeys(s: &Sim, skip: usize) -> Result<Vec<Value>> {
    let mut world = World::default();
    let mut rows = vec![];
    for (i, (t, ev)) in s.store.load_events()?.into_iter().enumerate() {
        if i >= skip
            && let Event::ActionResolved {
                id,
                actions,
                intent,
            } = &ev
        {
            for a in actions {
                if matches!(
                    a.primitive,
                    Primitive::Travel { .. } | Primitive::Relocate { .. }
                ) {
                    rows.push(
                        json!({"seq":i+1,"t":t,"id":id,"from":world.residents[id].city,
                        "intent":intent,"primitive":a.primitive,"ok":a.ok,"note":a.note,
                        "charge":-a.cash_delta_for(*id),"minutes":a.minutes}),
                    );
                }
            }
        }
        world.apply(t, &ev);
    }
    Ok(rows)
}

fn lane(source: &Path, dir: &Path, branch: bool, cut: SimTime, skip: usize) -> Result<Value> {
    let label = if branch { "B" } else { "A" };
    let paths = ["live", "restart", "long"].map(|k| dir.join(format!("{label}-{k}.db")));
    let make = |p: &Path| -> Result<Sim> {
        fs::copy(source, p)?;
        let mut s = open(p)?;
        if branch {
            s.start_transit(terms())?;
        }
        s.chunk_days = Some(7);
        Ok(s)
    };
    let mut live = make(&paths[0])?;
    drop(make(&paths[1])?);
    let mut samples = vec![];
    for day in [1, 7, 30, 90] {
        let mut replay = open(&paths[1])?;
        replay.chunk_days = Some(7);
        let end = cut.plus_days(day);
        // Interrupt *inside* each interval, not just between matching run commands.
        replay.run_until(SimTime((replay.world.now.0 + end.0) / 2))?;
        drop(replay);
        let mut replay = open(&paths[1])?;
        replay.chunk_days = Some(7);
        replay.run_until(end)?;
        drop(replay);
        live.run_until(end)?;
        let played = snapshot(&live)?;
        assert_eq!(snapshot(&open(&paths[1])?)?, played, "{label} day {day}");
        assert!(
            journal(&paths[0])? == journal(&paths[1])?,
            "journal {label} day {day}"
        );
        assert_eq!(played["cached"], 0);
        samples.push(played);
    }
    let mut long = make(&paths[2])?;
    long.run_until(cut.plus_days(90))?;
    assert!(journal(&paths[0])? == journal(&paths[2])?);
    assert_eq!(snapshot(&long)?, snapshot(&live)?);
    let laws = law_log(&live)?;
    if branch {
        assert_eq!(
            laws,
            [
                (cut, Change::Start { terms: terms() }),
                (cut.plus_days(30), Change::Expire)
            ]
        );
    } else {
        assert!(laws.is_empty());
    }
    let end = &live.world.residents;
    let people: Vec<_> = end
        .iter()
        .map(|(&id, r)| json!([id, r.born, r.city, r.cash_minor, r.alive, r.profession]))
        .collect();
    Ok(json!({"samples":samples,"trips":journeys(&live,skip)?,"people":people}))
}

// Ignore only the new law record and the resulting seq offset. Include every
// other event (even an unsuccessful action), not just the selected traveller.
fn first_difference(dir: &Path) -> Result<Value> {
    let a = journal(&dir.join("A-live.db"))?;
    let b = journal(&dir.join("B-live.db"))?;
    let mut ordinary = a.iter();
    let mut adjusted = b.iter().filter(|x| x.2 != "transit_v1");
    let brief = |x: &Row| json!({"seq":x.0,"t":x.1,"kind":x.2,"id":x.3});
    loop {
        let left = ordinary.next();
        let right = adjusted.next();
        match (left, right) {
            (None, None) => return Ok(Value::Null),
            (Some(x), Some(y)) if (x.1, &x.2, x.3, &x.4) == (y.1, &y.2, y.3, &y.4) => (),
            _ => return Ok(json!({"A":left.map(brief),"B":right.map(brief)})),
        }
    }
}

fn pair(seed: u64) -> Result<Value> {
    let f = Fixture::new()?;
    let src = f.world();
    let cut = SimTime(7 * 1440);
    let mut s = Sim::create(&src, pack()?, seed, 24, brain())?;
    s.run_until(cut)?;
    drop(s);
    let before = fs::read(&src)?;
    let skip = journal(&src)?.len();
    let a = lane(&src, &f.0, false, cut, skip)?;
    let b = lane(&src, &f.0, true, cut, skip)?;
    assert!(before == fs::read(&src)?);
    for i in 0..24 {
        assert_eq!(a["people"][i][0], b["people"][i][0]);
        assert_eq!(a["people"][i][1], b["people"][i][1]);
    }
    let first = first_difference(&f.0)?;
    Ok(json!({"seed":seed,"prefix":skip,"source_bytes":before.len(),"A":a,"B":b,"first":first}))
}

#[test]
#[ignore = "real 90-day paired simulation; see lab/world-v6/75-worlds"]
fn held_out() -> Result<()> {
    for seed in 750101..=750108 {
        println!("PAIR75 {}", pair(seed)?);
    }
    Ok(())
}

#[test]
#[ignore = "pilot; see lab/world-v6/75-worlds"]
fn pilot() -> Result<()> {
    println!("PAIR75 {}", pair(4701)?);
    Ok(())
}

#[test]
#[ignore = "fresh replication after observing the fare-text confound"]
fn replication() -> Result<()> {
    for seed in 750201..=750204 {
        println!("PAIR75 {}", pair(seed)?);
    }
    Ok(())
}
