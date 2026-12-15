//! Offline branching at exactly one weekly leisure slot. No save-file input.
#[path = "choice_long/shared.rs"]
mod shared;

use aiworld_core::{
    events::Event,
    life::{self, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, Primitive, WakeReason},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    store::Store,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde::Serialize;
use serde_json::{Value, json};
use shared::*;
use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
};

#[derive(Parser)]
struct Args {
    #[arg(long)]
    seed: u64,
    #[arg(long, default_value_t=1, value_parser=clap::value_parser!(u32).range(1..=200))]
    worlds: u32,
    #[arg(long, default_value_t=12, value_parser=clap::value_parser!(u32).range(5..=1000))]
    people: u32,
    /// Only expose the pre-decision menu. No altered branch is created.
    #[arg(long)]
    observe: bool,
}

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn fresh(seed: u64, people: u32) -> Result<Sim> {
    Sim::create_studio(Path::new(":memory:"), pack()?, seed, people, brain())
}

type Log = [(SimTime, Event)];

struct Slot {
    prefix: usize,
    start: SimTime,
    actor: u32,
    topic: String,
    ordinary: String,
    options: Vec<(Choice, Offer)>,
    state: World,
}

fn menu(w: &World, actor: u32, start: SimTime, items: &[ActivityInfo]) -> Result<Option<Slot>> {
    let r = &w.residents[&actor];
    let end = start.plus_days(1);
    let at = w.now;
    if !life::available(r, at)
        || at < start
        || at >= end
        || w.paths.get(&actor).is_some_and(|p| {
            p.pending.is_some() || p.last_session.is_some_and(|t| at.0 - t.0 < MIN_PER_DAY)
        })
    {
        return Ok(None);
    }
    let habit = life::habit(w, r, at);
    let topic = if habit.subject.is_empty() {
        life::field(r).to_owned()
    } else {
        habit.subject.clone()
    };
    let peer = contact(w, r, &habit);
    let mut options = Vec::new();
    let mut ordinary = "wait".to_string();
    for item in items {
        if let Ok((choice, mut proposal)) = offer(w, r, end, item, &topic, peer) {
            if choice == habit {
                ordinary.clone_from(&choice.activity);
            }
            proposal.context = Some(context(w, r, item, &choice, &topic));
            options.push((choice, proposal));
        }
    }
    if options
        .iter()
        .filter(|(c, _)| c.activity != ordinary)
        .count()
        < 2
    {
        return Ok(None);
    }
    options.sort_by(|a, b| a.0.activity.cmp(&b.0.activity));
    Ok(Some(Slot {
        prefix: 0,
        start,
        actor,
        topic,
        ordinary,
        options,
        state: w.clone(),
    }))
}

// Only fold the prefix. Stop before the optional routine, even if it was wait.
// As in Sim::reflect the queue advances at start, actions consume a separate local clock.
fn locate(events: &Log, pack: &Pack, items: &[ActivityInfo]) -> Result<Slot> {
    let mut w = World::default();
    let mut log = events.iter().enumerate();
    while let Some((i, (start, event))) = log.next() {
        w.apply(*start, event);
        let Event::Reflected {
            id,
            reason: WakeReason::Weekly,
            intents,
            source,
            ..
        } = event
        else {
            continue;
        };
        if *start < w.start.plus_days(7)
            || source.as_deref() != Some("mock-v1")
            || intents.len() >= 3
        {
            continue;
        }
        let mut clock = *start;
        let mut explicit = false;
        for _ in intents {
            let Some((
                _,
                (
                    t,
                    ev @ Event::ActionResolved {
                        id: actor, actions, ..
                    },
                ),
            )) = log.next()
            else {
                anyhow::bail!("Missing primary intent")
            };
            ensure!(id == actor && *t == clock);
            explicit |= actions.iter().any(|a| {
                matches!(
                    a.primitive,
                    Primitive::Leisure { .. }
                        | Primitive::SpendTime {
                            activity: Activity::Study,
                            ..
                        }
                )
            });
            w.apply(*t, ev);
            clock = clock.plus_minutes(actions.iter().map(|a| a.minutes).sum());
        }
        if explicit {
            continue;
        }
        w.now = clock;
        w.price_level = pack.inflation_at(*start);
        if let Some(mut slot) = menu(&w, *id, *start, items)? {
            slot.prefix = i + 1 + intents.len();
            return Ok(slot);
        }
    }
    anyhow::bail!("No eligible slot; do not replace this seed")
}

struct Scratch(PathBuf);

impl Scratch {
    fn new() -> Result<Self> {
        let path = std::env::temp_dir().join(format!(
            "choice-long-{}-{:x}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)?
                .as_nanos()
        ));
        fs::create_dir(&path)?;
        Ok(Self(path))
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[derive(Serialize, PartialEq, Debug)]
struct Follow {
    declined: bool,
    alive: Vec<bool>,
    levels: Vec<[f64; 3]>,
}

fn same_log(a: &Log, b: &Log) -> Result<()> {
    ensure!(
        a == b,
        "Game log diverged: {:?} (lengths {}, {})",
        a.iter().zip(b).position(|(x, y)| x != y),
        a.len(),
        b.len()
    );
    Ok(())
}

fn follow(
    slot: &Slot,
    log: &Log,
    scratch: &Scratch,
    opt: Option<&(Choice, Offer)>,
) -> Result<Follow> {
    let path = scratch.0.join("branch.sqlite");
    let at = slot.state.now;
    let id = slot.actor;
    let mut declined = false;
    // Rebuild from the same prefix, not from the last branch. The optional
    // action has already consumed its slot; do not reschedule this reflection.
    {
        let store = Store::create(&path)?;
        store.begin()?;
        for (t, ev) in &log[..slot.prefix] {
            store.append(*t, ev)?;
        }
        if let Some((c, proposal)) = opt {
            let (immediate, a) = branch(
                &slot.state,
                id,
                &slot.topic,
                slot.start.plus_days(1),
                c,
                proposal,
            )?;
            declined = immediate.declined;
            store.append(
                at,
                &Event::ActionResolved {
                    id,
                    intent: c.label(),
                    actions: vec![a],
                },
            )?;
        }
        store.meta_set("now", &slot.start.0.to_string())?;
        store.commit()?;
    }
    let mut sim = Sim::open(&path, pack()?, brain())?;
    sim.world.price_level = slot.state.price_level;
    if opt.is_some() {
        ensure!(sim.world.paths[&id].last_session == Some(at));
    } else {
        ensure!(sim.world.digest() == slot.state.digest());
    }
    let mut result = Follow {
        declined,
        alive: vec![],
        levels: vec![],
    };
    for week in [1, 4, 12] {
        sim.run_until(at.plus_days(week * 7))?;
        result.alive.push(sim.world.residents[&id].alive);
        result.levels.push(levels(&sim.world, id, &slot.topic));
    }
    if opt.map_or("wait", |(c, _)| &c.activity) == slot.ordinary {
        same_log(log, &sim.store.load_events()?)?;
    }
    drop(sim);
    fs::remove_file(path)?;
    Ok(result)
}

fn generate(seed: u64, people: u32, observe: bool) -> Result<Value> {
    let mut sim = fresh(seed, people)?;
    let initial = sim.world.digest();
    let items = catalog(&sim.world)?;
    sim.run_until(sim.world.start.plus_days(14))?;
    let slot = locate(&sim.store.load_events()?, &sim.pack, &items)?;
    let at = slot.state.now;
    let mut row = json!({
        "seed":seed, "people":people, "initial":format!("{initial:016x}"),
        "pack":format!("{:016x}",sim.pack.hash), "resident":slot.actor,
        "subject":slot.topic, "at":at, "start":slot.start,
        "input":{"ordinary":slot.ordinary, "offers":slot.options.iter().map(|(_,o)|o).collect::<Vec<_>>()}
    });
    let end = at.plus_days(12 * 7);
    sim.run_until(end)?;
    let log = sim.store.load_events()?;
    row["journal"] = json!(format!("{:016x}", fnv1a(&serde_json::to_vec(&log)?)));
    if observe {
        let mut plain = fresh(seed, people)?;
        plain.run_until(end)?;
        same_log(&log, &plain.store.load_events()?)?;
    } else {
        let scratch = Scratch::new()?;
        let mut outcomes = BTreeMap::new();
        outcomes.insert("wait", follow(&slot, &log, &scratch, None)?);
        for option in &slot.options {
            outcomes.insert(
                &option.0.activity,
                follow(&slot, &log, &scratch, Some(option))?,
            );
        }
        row["outcomes"] = json!(outcomes);
    }
    Ok(row)
}

fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(
        args.seed.checked_add(u64::from(args.worlds - 1)).is_some(),
        "Seed overflow"
    );
    for i in 0..args.worlds {
        println!(
            "{}",
            generate(args.seed + u64::from(i), args.people, args.observe)?
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn prepared() -> Result<(Slot, Vec<(SimTime, Event)>, Sim)> {
        let mut sim = fresh(2400001, 8)?;
        let items = catalog(&sim.world)?;
        sim.run_until(sim.world.start.plus_days(14))?;
        let slot = locate(&sim.store.load_events()?, &sim.pack, &items)?;
        sim.run_until(slot.state.now.plus_days(84))?;
        Ok((slot, sim.store.load_events()?, sim))
    }

    #[test]
    fn prefix_alone_reconstructs_decision() -> Result<()> {
        let (slot, log, sim) = prepared()?;
        let items = catalog(&fresh(2400001, 8)?.world)?;
        let early = locate(&log[..slot.prefix], &sim.pack, &items)?;
        assert_eq!(slot.state.digest(), early.state.digest());
        assert_eq!(slot.state.now, early.state.now);
        assert_eq!(slot.options, early.options);
        assert_eq!(slot.ordinary, early.ordinary);
        assert!(locate(&log[..slot.prefix - 1], &sim.pack, &items).is_err());
        Ok(())
    }

    #[test]
    fn alternatives_cannot_spend_the_same_window_twice() -> Result<()> {
        let (slot, log, _) = prepared()?;
        let scratch = Scratch::new()?;
        let digest = slot.state.digest();
        let expected = follow(&slot, &log, &scratch, None)?;
        let (c, proposal) = &slot.options[0];
        let _ = follow(&slot, &log, &scratch, slot.options.first())?;
        assert_eq!(expected, follow(&slot, &log, &scratch, None)?);
        assert_eq!(slot.state.digest(), digest);
        let (_, a) = branch(
            &slot.state,
            slot.actor,
            &slot.topic,
            slot.start.plus_days(1),
            c,
            proposal,
        )?;
        let mut copy = slot.state.clone();
        copy.apply(
            copy.now,
            &Event::ActionResolved {
                id: slot.actor,
                intent: c.label(),
                actions: vec![a],
            },
        );
        assert!(menu(&copy, slot.actor, slot.start, &catalog(&copy)?)?.is_none());
        Ok(())
    }

    #[test]
    fn explicit_turn_and_cancel_preserve_priority() -> Result<()> {
        let mut sim = fresh(2400002, 12)?;
        let actor = sim
            .world
            .alive_ids()
            .into_iter()
            .find(|id| life::available(&sim.world.residents[id], sim.world.now))
            .unwrap();
        let items = catalog(&sim.world)?;
        let t = sim.world.now;
        let c = Choice {
            activity: "walk".into(),
            ..Default::default()
        };
        sim.set_turn(actor, Some(c.clone()))?;
        assert!(menu(&sim.world, actor, t, &items)?.is_none());
        assert_eq!(sim.world.paths[&actor].pending.as_ref(), Some(&c));
        sim.set_turn(actor, None)?;
        assert!(menu(&sim.world, actor, t, &items)?.is_some());
        Ok(())
    }

    #[test]
    fn no_cash_or_available_peer_no_fee_or_invite() -> Result<()> {
        let mut sim = fresh(2400003, 12)?;
        let t = sim.world.now;
        let items = catalog(&sim.world)?;
        for (&id, r) in sim.world.residents.iter_mut() {
            r.born = t.plus_days(-25 * 365);
            r.cash_minor = 0;
            if id != 1 {
                r.jail_until = Some(t.plus_days(1));
            }
        }
        let slot = menu(&sim.world, 1, t, &items)?.unwrap();
        assert!(
            slot.options
                .iter()
                .all(|(c, o)| c.activity != "invite" && o.price_minor == 0)
        );
        assert!(slot.options.iter().any(|(c, _)| c.activity == "walk"));
        assert!(menu(&sim.world, 1, t.plus_days(-1).plus_minutes(9), &items)?.is_none());
        Ok(())
    }

    #[test]
    fn shadow_is_read_only_and_missing_event_is_detected() -> Result<()> {
        let (slot, mut log, sim) = prepared()?;
        let observed = generate(2400001, 8, true)?;
        assert_eq!(
            observed["journal"],
            format!("{:016x}", fnv1a(&serde_json::to_vec(&log)?))
        );
        assert!(observed.get("outcomes").is_none());
        assert_eq!(observed["input"]["ordinary"], slot.ordinary);
        log.remove(slot.prefix - 1);
        assert!(same_log(&log, &sim.store.load_events()?).is_err());
        Ok(())
    }

    #[test]
    fn reject_empty_or_oversized_cli_requests() {
        for args in [
            ["--worlds", "0"],
            ["--worlds", "201"],
            ["--people", "1001"],
            ["--people", "0"],
        ] {
            assert!(
                Args::try_parse_from(["choice_long", "--seed", "1", args[0], args[1]]).is_err()
            );
        }
    }
}
