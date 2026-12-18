//! Accepted initiatives in fresh, offline worlds. One manifest, then one JSON line per world.
use aiworld_core::{
    events::Event,
    initiatives::{Action, Card, Record, Stage, Track},
    life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, ResidentId},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    time::{MIN_PER_WEEK, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde::Serialize;
use serde_json::json;
use std::{
    collections::BTreeSet,
    fs,
    path::{Path, PathBuf},
};

const HORIZON: i64 = 26;
const FEATURES: [&str; 16] = [
    "venture",
    "research",
    "civic",
    "art",
    "has_parent",
    "invited",
    "energy",
    "health",
    "mood",
    "fatigue",
    "conscientiousness",
    "openness",
    "field_skill",
    "log1p_cash_uah",
    "other_adults",
    "other_matching_jobs",
];

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 9101, value_parser = clap::value_parser!(u64).range(9101..))]
    seed: u64,
    #[arg(long, default_value_t = 8, value_parser = clap::value_parser!(u32).range(1..=200))]
    worlds: u32,
    #[arg(long, default_value_t = 16, value_parser = clap::value_parser!(u32).range(12..=20))]
    people: u32,
    /// Total simulated weeks, including the 26-week follow-up.
    #[arg(long, default_value_t = 78, value_parser = clap::value_parser!(u32).range(26..=260))]
    weeks: u32,
}

// The judge permits only one accepted initiative per intent. Never infer acceptance
// from a generated title, a plan or a rejected primitive.
fn accepted(event: &Event) -> Option<(ResidentId, &Action, &Record)> {
    let Event::ActionResolved { id, actions, .. } = event else {
        return None;
    };
    actions.iter().filter(|a| a.ok).find_map(|a| {
        let Primitive::Initiative { action } = &a.primitive else {
            return None;
        };
        a.effects.iter().find_map(|(who, delta)| match delta {
            Delta::Initiative { record } if who == id => Some((*id, action, record.as_ref())),
            _ => None,
        })
    })
}

struct Snapshot<'a> {
    seq: usize,
    proposal: &'a Card,
    x: [f64; FEATURES.len()],
}

fn features(w: &World, c: &Card) -> [f64; FEATURES.len()] {
    let r = &w.residents[&c.owner];
    let mut adults = 0.;
    let mut matching = 0.;
    for peer in w.residents.values() {
        if peer.id != r.id && peer.alive && peer.age(c.created) >= 18 {
            adults += 1.;
            if peer
                .profession
                .as_deref()
                .is_some_and(|job| life::profession_field(job) == c.field)
            {
                matching += 1.;
            }
        }
    }
    [
        f64::from(c.track == Track::Venture),
        f64::from(c.track == Track::Research),
        f64::from(c.track == Track::Civic),
        f64::from(c.track == Track::Art),
        f64::from(c.parent.is_some()),
        f64::from(c.invite.is_some()),
        r.body.energy.into(),
        r.body.health.into(),
        r.body.mood.into(),
        w.paths.get(&r.id).map_or(0., |p| p.fatigue as f64),
        r.traits.conscientiousness.into(),
        r.traits.openness.into(),
        life::effective(w, r, &c.field, c.created).into(),
        libm::log1p(r.cash_minor.max(0) as f64 / 100.),
        adults,
        matching,
    ]
}

// Replay in insertion order, exactly as Sim::open does. The feature extractor sees
// only the prefix immediately before applying the accepted Propose (even before
// its energy debit). A later Save can also be Draft, e.g. an invitation reply.
fn snapshots(events: &[(SimTime, Event)]) -> Result<(Vec<Snapshot<'_>>, u64)> {
    let mut prefix = World::default();
    let mut proposals = Vec::new();
    for (seq, (at, event)) in events.iter().enumerate() {
        if let Some((who, Action::Propose { .. }, Record::Save { card, step: None })) =
            accepted(event)
        {
            ensure!(
                who == card.owner && card.stage == Stage::Draft && card.created == card.updated
            );
            ensure!(!prefix.initiatives.items.contains_key(&card.id));
            proposals.push(Snapshot {
                seq,
                proposal: card,
                x: features(&prefix, card),
            });
        }
        prefix.apply(*at, event);
    }
    Ok((proposals, prefix.digest()))
}

#[derive(Default, Debug, PartialEq, Serialize)]
struct Targets {
    published: bool,
    adopted: bool,
    stopped: bool,
    // Post-hoc audit only: receipts minus direct trial expenses, not a model input.
    positive_net: bool,
}

fn labels(c: &Card, later: &[(SimTime, Event)], until: SimTime) -> Option<Targets> {
    let end = c.created.plus_minutes(HORIZON * MIN_PER_WEEK);
    if end > until {
        return None; // Even known early successes and failures must have full follow-up.
    }
    let in_window = |t| c.created < t && t <= end;
    let mut y = Targets::default();
    let mut partner = None;
    let mut publication = None;
    let mut net_minor = 0;
    let mut users = BTreeSet::new();
    for (at, event) in later {
        // Registry::close_for also stops active work without a Save on death.
        if let Event::Died { id, .. } = event
            && in_window(*at)
            && !y.published
            && (*id == c.owner || Some(*id) == partner)
        {
            y.stopped = true;
            break;
        }
        match accepted(event) {
            Some((_, _, Record::Save { card, step }))
                if card.id == c.id && c.created <= card.updated && card.updated <= end =>
            {
                // A different resident can reply in the proposal minute. This
                // changes who can close a project, but is not itself an outcome.
                partner = card.partner;
                if card.updated == c.created {
                    continue;
                }
                if let Some(s) = step {
                    net_minor -= s.cost_minor;
                }
                match card.stage {
                    Stage::Stopped => {
                        y.stopped = true;
                        break;
                    }
                    Stage::Published => {
                        // The transition time is on the saved card, not the log envelope.
                        publication = Some((card.updated, i64::from(card.fee_uah) * 100));
                        y.published = true;
                    }
                    _ => (),
                }
            }
            Some((who, _, Record::Use { id }))
                if *id == c.id && in_window(*at) && who != c.owner && Some(who) != partner =>
            {
                // Use carries no timestamp: Registry::apply records the event time.
                if let Some((published, fee)) = publication
                    && published <= *at
                    && users.insert(who)
                {
                    y.adopted = true;
                    net_minor += fee;
                }
            }
            _ => (),
        }
    }
    y.positive_net = net_minor > 0;
    Some(y)
}

// A generator-only hash misses engine changes between the pilot and later
// shards. Fingerprint the source checkout taken at launch (not IDs in x).
fn engine_hash(root: &Path) -> Result<u64> {
    let mut files = [
        "Cargo.toml",
        "Cargo.lock",
        "core/Cargo.toml",
        "lab/study-v1.json",
        "data/initiative-needs/needs.jsonl",
        "lab/initiatives/weights.json",
    ]
    .map(PathBuf::from)
    .to_vec();
    let mut dirs = vec![PathBuf::from("core/src")];
    while let Some(dir) = dirs.pop() {
        for entry in fs::read_dir(root.join(&dir))? {
            let entry = entry?;
            let path = dir.join(entry.file_name());
            let ty = entry.file_type()?;
            if ty.is_dir() {
                dirs.push(path);
            } else if ty.is_file() && path.extension().is_some_and(|ext| ext == "rs") {
                files.push(path);
            }
        }
    }
    files.sort();
    let mut digest = Vec::new();
    for path in files {
        digest.extend_from_slice(path.to_string_lossy().replace('\\', "/").as_bytes());
        digest.push(0);
        digest.extend_from_slice(&fnv1a(&fs::read(root.join(path))?).to_le_bytes());
    }
    Ok(fnv1a(&digest))
}

fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(
        args.seed.checked_add(u64::from(args.worlds - 1)).is_some(),
        "seed overflow"
    );
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("..");
    let path = root.join("data/world/kyiv-2019");
    println!(
        "{}",
        json!({
            "schema": "initiatives-v1", "features": FEATURES,
            "engine_fnv1a": format!("{:016x}", engine_hash(&root)?),
            "generator_fnv1a": format!("{:016x}", fnv1a(include_bytes!("initiative_dataset.rs"))),
            "seed": args.seed, "worlds": args.worlds, "people": args.people,
            "weeks": args.weeks, "horizon_weeks": HORIZON,
        })
    );
    for offset in 0..args.worlds {
        let seed = args.seed + u64::from(offset);
        let mut sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(&path)?,
            seed,
            args.people,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        let until = sim
            .world
            .now
            .plus_minutes(i64::from(args.weeks) * MIN_PER_WEEK);
        sim.run_until(until)?;
        let events = sim.store.load_events()?;
        let (proposals, digest) = snapshots(&events)?;
        ensure!(digest == sim.world.digest(), "replay mismatch in {seed}");
        ensure!(proposals.len() == sim.world.initiatives.items.len());
        let rows: Vec<_> = proposals.iter().filter_map(|s| {
            let y = labels(s.proposal, &events[s.seq + 1..], until)?;
            Some(json!({"created": s.proposal.created, "field": s.proposal.field, "x": s.x, "y": y}))
        }).collect();
        println!(
            "{}",
            json!({
                "seed": seed, "until": until, "pack": format!("{:016x}", sim.pack.hash),
                "digest": format!("{digest:016x}"), "accepted": proposals.len(), "rows": rows,
            })
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use aiworld_core::model::ResolvedAction;

    fn draft() -> Card {
        Card {
            id: 7,
            owner: 1,
            partner: None,
            invite: Some(2),
            title: "T".into(),
            need: "N".into(),
            method: "M".into(),
            field: "writing".into(),
            track: Track::Venture,
            parent: None,
            stage: Stage::Draft,
            created: SimTime(10),
            updated: SimTime(10),
            attempts: 0,
            fee_uah: 0,
            users: 0,
            owner_work: false,
            partner_work: false,
        }
    }

    fn event(who: u32, action: Action, record: Record) -> Event {
        let mut a = ResolvedAction::new(Primitive::Initiative { action });
        a.ok = true;
        a.effects.push((
            who,
            Delta::Initiative {
                record: Box::new(record),
            },
        ));
        Event::ActionResolved {
            id: who,
            intent: String::new(),
            actions: vec![a],
        }
    }

    fn publish(at: SimTime) -> Event {
        let c = Card {
            updated: at,
            stage: Stage::Published,
            fee_uah: 30,
            partner: Some(2),
            invite: None,
            ..draft()
        };
        event(
            1,
            Action::Publish {
                id: c.id,
                fee_uah: c.fee_uah,
            },
            Record::Save {
                card: c,
                step: None,
            },
        )
    }

    fn adopt(who: u32) -> Event {
        event(who, Action::Adopt { id: 7 }, Record::Use { id: 7 })
    }

    #[test]
    fn exact_horizon_uses_transition_time_and_external_use() {
        let end = draft().created.plus_days(182);
        let late = end.plus_minutes(1);
        let mut log = vec![
            (late, publish(end)),
            (end, adopt(1)),
            (end, adopt(2)),
            (late, adopt(3)),
        ];
        let y = labels(&draft(), &log, late).unwrap();
        assert!(y.published && !y.adopted && !y.positive_net);
        log.push((end, adopt(3)));
        let y = labels(&draft(), &log, end).unwrap();
        assert!(y.published && y.adopted && y.positive_net);
        log[0] = (end, publish(late));
        assert_eq!(labels(&draft(), &log, late), Some(Targets::default()));
    }

    #[test]
    fn stopped_is_negative_but_short_follow_up_is_never_a_label() {
        let end = draft().created.plus_days(182);
        let stop = Card {
            stage: Stage::Stopped,
            updated: SimTime(80),
            ..draft()
        };
        let closed = event(
            1,
            Action::Stop { id: 7 },
            Record::Save {
                card: stop,
                step: None,
            },
        );
        let death = Event::Died {
            id: 1,
            cause: String::new(), settlement: aiworld_core::model::Settlement::Legacy,
        };
        for event in [closed, death] {
            let log = [(SimTime(80), event), (end, publish(end))];
            assert_eq!(
                labels(&draft(), &log, end),
                Some(Targets {
                    stopped: true,
                    ..Targets::default()
                })
            );
            assert_eq!(labels(&draft(), &log, end.plus_minutes(-1)), None);
        }
        let log = [(SimTime(80), publish(SimTime(80))), (SimTime(90), adopt(3))];
        assert_eq!(labels(&draft(), &log, end.plus_minutes(-1)), None);
        assert_eq!(labels(&draft(), &[], end), Some(Targets::default()));
    }

    #[test]
    fn proposal_vector_is_invariant_to_the_future() -> Result<()> {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(&dir)?,
            9101,
            16,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        let mut log = sim.store.load_events()?;
        let c = draft();
        let propose = Action::Propose {
            title: c.title.clone(),
            need: c.need.clone(),
            method: c.method.clone(),
            field: c.field.clone(),
            track: c.track,
            parent: None,
            invite: c.invite,
        };
        let mut rejected = ResolvedAction::new(Primitive::Initiative {
            action: propose.clone(),
        });
        rejected.ok = false;
        log.push((
            c.created,
            Event::ActionResolved {
                id: 1,
                intent: String::new(),
                actions: vec![rejected],
            },
        ));
        log.push((
            c.created,
            event(
                1,
                propose,
                Record::Save {
                    card: c.clone(),
                    step: None,
                },
            ),
        ));
        let expected = snapshots(&log)?.0[0].x;
        let reply = Card {
            partner: Some(2),
            invite: None,
            updated: SimTime(20),
            ..c
        };
        log.push((
            SimTime(20),
            event(
                2,
                Action::Reply {
                    id: 7,
                    accept: true,
                },
                Record::Save {
                    card: reply,
                    step: None,
                },
            ),
        ));
        log.push((
            SimTime(30),
            Event::Payday {
                id: 1,
                amount_minor: 1000000,
            },
        ));
        log.push((SimTime(40), publish(SimTime(40))));
        log.push((SimTime(50), adopt(3)));
        let (rows, _) = snapshots(&log)?;
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].x, expected);
        assert_eq!(expected[5], 1.);
        Ok(())
    }

    #[test]
    fn same_minute_reply_matters_for_a_later_team_closure() {
        let c = draft();
        let end = c.created.plus_days(182);
        let mut later = vec![(
            c.created.plus_days(3),
            Event::Died {
                id: 2,
                cause: String::new(), settlement: aiworld_core::model::Settlement::Legacy,
            },
        )];
        // Death of an unconfirmed invitee merely cancels the invitation.
        assert!(!labels(&c, &later, end).unwrap().stopped);
        let joined = Card {
            invite: None,
            partner: Some(2),
            ..c.clone()
        };
        later.insert(
            0,
            (
                c.created,
                event(
                    2,
                    Action::Reply {
                        id: c.id,
                        accept: true,
                    },
                    Record::Save {
                        card: joined,
                        step: None,
                    },
                ),
            ),
        );
        assert!(labels(&c, &later, end).unwrap().stopped);
        // Death after publication must not undo it.
        later.insert(1, (c.created.plus_days(2), publish(c.created.plus_days(2))));
        let y = labels(&c, &later, end).unwrap();
        assert!(y.published && !y.stopped);
    }

    #[test]
    fn profit_counts_failed_steps_and_only_distinct_in_window_users() {
        let c = draft();
        let end = c.created.plus_days(182);
        let at = c.created.plus_days(3);
        let work = event(
            1,
            Action::Work {
                id: c.id,
                note: String::new(),
            },
            Record::Save {
                card: Card {
                    updated: at,
                    attempts: 1,
                    ..c.clone()
                },
                step: Some(aiworld_core::initiatives::Step {
                    at,
                    who: 1,
                    note: String::new(),
                    passed: false,
                    cost_minor: 3000,
                }),
            },
        );
        let published = at.plus_days(21);
        let mut later = vec![
            (at, work),
            (published, publish(published)),
            (published.plus_minutes(-1), adopt(5)),
            (end, adopt(3)),
            (end, adopt(3)),
            (end.plus_minutes(1), adopt(4)),
        ];
        let y = labels(&c, &later, end.plus_days(1)).unwrap();
        assert!(y.adopted && !y.positive_net); // one fee of 30 UAH exactly covers costs
        later.push((end, adopt(6)));
        assert!(labels(&c, &later, end).unwrap().positive_net);
    }

    #[test]
    fn real_mock_prefix_is_unchanged_after_follow_up() -> Result<()> {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let mut sim = Sim::create(
            Path::new(":memory:"),
            Pack::load(&dir)?,
            9101,
            16,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        let cut = sim.world.now.plus_days(7);
        sim.run_until(cut)?;
        let first = sim.store.load_events()?;
        let (initial, digest) = snapshots(&first)?;
        assert_eq!(digest, sim.world.digest());
        assert!(!initial.is_empty());
        assert!(
            initial
                .iter()
                .all(|s| labels(s.proposal, &first[s.seq + 1..], cut).is_none())
        );
        let end = cut.plus_days(182);
        sim.run_until(end)?;
        let all = sim.store.load_events()?;
        let (complete, digest) = snapshots(&all)?;
        assert_eq!(digest, sim.world.digest());
        let eligible: Vec<_> = complete
            .iter()
            .filter(|s| labels(s.proposal, &all[s.seq + 1..], end).is_some())
            .collect();
        assert_eq!(initial.len(), eligible.len());
        for (a, b) in initial.iter().zip(eligible) {
            assert_eq!(a.proposal, b.proposal);
            assert_eq!(a.x, b.x);
        }
        Ok(())
    }
}
