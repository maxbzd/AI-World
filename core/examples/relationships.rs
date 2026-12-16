//! Independent synthetic evaluation of new-world relationship choices (№76).
//! Input: seed, population, days, arm and optional stop day. Never opens user data.
use aiworld_core::{
    casting::CastBrief,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Marital, Primitive, WakeReason},
    pack::Pack,
    relationships::{self as policy, Activity, Frequency, Interest, Options, key},
    rng::fnv1a,
    sim::Sim,
    time::MIN_PER_DAY,
    world::World,
};
use anyhow::{Result, bail, ensure};
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::{self, BufRead},
    path::Path,
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn mode(arm: &str) -> Result<Option<Options>> {
    if arm == "A" {
        return Ok(None);
    }
    let frequency = match arm {
        "R" => Frequency::Rare,
        "P" | "Q" => Frequency::Occasional,
        "Z" => Frequency::Off,
        "M" | "C" | "S" | "E" | "D" | "X" => Frequency::Regular,
        _ => bail!("Unknown arm {arm}"),
    };
    Ok(Some(Options {
        frequency,
        different_only: matches!(arm, "C" | "X"),
        activities: matches!(arm, "S" | "D" | "R" | "Z" | "X" | "P" | "Q"),
        express: matches!(arm, "E" | "D" | "R" | "Z" | "X" | "Q"),
    }))
}

#[derive(Serialize, Default)]
struct Stats {
    events: usize,
    weekly: usize,
    offers: usize,
    willing: usize,
    joint_wishes: usize,
    date_wishes: usize,
    calendar_due: usize,
    calendar_met: usize,
    meetings: usize,
    attended: usize,
    warm: usize,
    joint: usize,
    joint_shown: usize,
    joint_warm: usize,
    joint_minutes: i64,
    joint_pairs: usize,
    repeat_joint: usize,
    repeat_contacts: usize,
    friends: usize,
    asymmetric_friends: usize,
    friends_after_no: usize,
    asks: usize,
    denied_by_status: usize,
    not_ready: usize,
    partial: usize,
    sender_pause: usize,
    sender_contacts: usize,
    sender_time: usize,
    sender_preference: usize,
    sender_trust: usize,
    recipient_pause: usize,
    recipient_contacts: usize,
    recipient_time: usize,
    recipient_preference: usize,
    recipient_trust: usize,

    mutual: usize,
    accepted: usize,
    refusals: usize,
    judge_no: usize,
    blocked: usize,
    after_no: usize,
    refused_again: usize,
    inside_pause: usize,
    outside_district: usize,
    after_joint: usize,
    accepted_after_joint: usize,
    pairs: usize,
    same: usize,
    splits: usize,
    marriages: usize,
    deaths_in_pair: usize,
    alive: usize,
    paired: usize,
    alone: usize,
    alone_paired: usize,
    unique_people: usize,
    negative_wallets: usize,
    actions: usize,
}
type Pair = (u32, u32);
type Trace = BTreeMap<Pair, Vec<Value>>;

fn measure(seed: u64, n: u32, days: i64, arm: &str, split: i64) -> Result<Value> {
    let plain = arm.strip_prefix("old").unwrap_or(arm);
    let options = mode(plain)?;
    let legacy = options.is_none();
    let db = if split > 0 {
        Path::new("restart76.db")
    } else {
        Path::new(":memory:")
    };
    ensure!((0..days).contains(&split) && (1..=1000).contains(&n) && days <= 366);
    if split > 0 {
        ensure!(!db.exists(), "start in an empty scratch folder")
    }
    let mut sim = if let Some(o) = options {
        Sim::create_with_relationships(db, pack()?, seed, n, brain(), true, o)?
    } else {
        Sim::create_studio(db, pack()?, seed, n, brain())?
    };
    if plain == arm {
        ensure!(sim.cast_batch(CastBrief::Realistic, None, true, |_, _, _| {})? == n);
    }
    let initial = format!("{:016x}", sim.world.digest());
    if split > 0 {
        sim.run_until(sim.world.start.plus_days(split))?;
        let expected = sim.world.relationships.clone();
        let digest = sim.world.digest();
        drop(sim);
        sim = Sim::open_saved(db, pack()?, brain())?;
        ensure!(
            sim.world.digest() == digest && sim.world.relationships == expected,
            "restart diverged at {seed} / {arm} / {split}"
        );
    }
    sim.run_until(sim.world.start.plus_days(days))?;
    let log = sim.store.load_events()?;
    let journal = format!("{:016x}", fnv1a(&serde_json::to_vec(&log)?));
    let digest = format!("{:016x}", sim.world.digest());
    let mut w = World::default();
    // This is a read-only filter on A's actual asks, not an alternative history.
    w.relationships.options = options.or(mode("M")?);
    let mut s = Stats {
        events: log.len(),
        ..Stats::default()
    };
    let mut friends = BTreeSet::new();
    let mut asym = BTreeSet::new();
    let mut later = BTreeSet::new();
    let mut paired = BTreeSet::new();
    let mut people = BTreeSet::new();
    let mut seen = BTreeSet::new();
    let mut joint: BTreeMap<(Pair, String), BTreeSet<i64>> = BTreeMap::new();
    let mut repeats = BTreeSet::new();
    let mut trace = Trace::new();
    let mut selected = BTreeMap::<&str, Pair>::new();
    let mut declined = BTreeMap::<Pair, i64>::new();

    for (index, (at, e)) in log.iter().enumerate() {
        let seq = index + 1;
        let day = at.0.div_euclid(MIN_PER_DAY);
        match e {
            Event::Reflected {
                id,
                reason: WakeReason::Weekly,
                intents,
                ..
            } => {
                s.weekly += 1;
                let v = w.view(*id, *at);
                s.offers += usize::from(v.shared_activity.is_some());
                s.willing += usize::from(
                    v.express_interest.is_some()
                        || v.nearby.iter().any(|o| {
                            o.closeness > 0.1
                                && v.relationships.as_ref().is_some_and(|x| x.contains(&o.id))
                        }),
                );
                s.date_wishes += intents
                    .iter()
                    .filter(|i| i.starts_with("ask ") && i.ends_with(" out"))
                    .count();
                s.joint_wishes += intents
                    .iter()
                    .filter(|i| {
                        v.shared_activity
                            .as_ref()
                            .is_some_and(|a| a.intent() == **i)
                    })
                    .count();
            }
            Event::Effects { effects, .. } => {
                for (id, d) in effects {
                    // Each booking emits two outcomes; count just one side.
                    if let Delta::Life { record } = d
                        && let aiworld_core::life::Change::Calendar {
                            booking: None,
                            other,
                            attended,
                            failed,
                            ..
                        } = record.as_ref()
                        && id < other
                        && (*attended || *failed)
                    {
                        s.calendar_due += 1;
                        s.calendar_met += usize::from(*attended);
                    }
                    if let Delta::Uncouple { with } = d {
                        s.splits += 1;
                        let p = key(*id, *with);
                        trace
                            .entry(p)
                            .or_default()
                            .push(json!({"seq":seq,"at":at.date_string(),"kind":"split"}));
                        selected.entry("split").or_insert(p);
                    }
                }
            }
            Event::Died { id, .. } => {
                s.deaths_in_pair += usize::from(w.residents[id].partner.is_some())
            }
            Event::ActionResolved { id, actions, .. } => {
                let a = &w.residents[id];
                let mut batch = false;
                for (idx, x) in actions.iter().enumerate() {
                    s.actions += 1;
                    match x.primitive {
                        Primitive::Meet { who, ref place } => {
                            s.meetings += 1;
                            let p = key(*id, who);
                            let shown = policy::attended(*id, who, x);
                            let warm = policy::exchanges(x).contains(&p);
                            s.attended += usize::from(shown);
                            s.warm += usize::from(warm);
                            let common = Activity::from_place(place).is_some();
                            if common {
                                s.joint += 1;
                                s.joint_shown += usize::from(shown);
                                s.joint_warm += usize::from(warm);
                                s.joint_minutes += x.minutes;
                                if shown {
                                    let dates = joint.entry((p, place.clone())).or_default();
                                    dates.insert(day);
                                    if dates.len() >= 2 {
                                        repeats.insert(p);
                                        selected.entry("repeated_activity").or_insert(p);
                                    }
                                }
                            }
                            trace.entry(p).or_default().push(json!({
                                "seq":seq,"at":at.date_string(),"by":id,"kind":if common{"shared"}else{"meet"},
                                "place":place,"minutes":x.minutes,"present":shown,"warm":warm,"note":x.note
                            }));
                        }
                        Primitive::Date { who } => {
                            s.asks += 1;
                            let p = key(*id, who);
                            let b = &w.residents[&who];
                            let tr = w.relationships.track(*id, who);
                            s.outside_district += usize::from(a.district != b.district);
                            s.after_joint += usize::from(repeats.contains(&p));
                            let gate = policy::gate(&w, a, &x.primitive, *at, &mut batch);
                            let stage = match gate {
                                Ok(()) => {
                                    s.mutual += 1;
                                    "both_ready"
                                }
                                Err(policy::DECLINED) => {
                                    s.partial += 1;
                                    match w.relationships.obstacle(b, a, *at).expect("not ready") {
                                        policy::NotReady::Pause => s.recipient_pause += 1,
                                        policy::NotReady::Contacts => s.recipient_contacts += 1,
                                        policy::NotReady::Time => s.recipient_time += 1,
                                        policy::NotReady::Preference => s.recipient_preference += 1,
                                        policy::NotReady::Trust => s.recipient_trust += 1,
                                    }
                                    "recipient_not_ready"
                                }
                                Err("пока нет намерения") => {
                                    s.not_ready += 1;
                                    match w.relationships.obstacle(a, b, *at).expect("not ready") {
                                        policy::NotReady::Pause => s.sender_pause += 1,
                                        policy::NotReady::Contacts => s.sender_contacts += 1,
                                        policy::NotReady::Time => s.sender_time += 1,
                                        policy::NotReady::Preference => s.sender_preference += 1,
                                        policy::NotReady::Trust => s.sender_trust += 1,
                                    }
                                    "initiator_not_ready"
                                }
                                Err(_) => {
                                    s.denied_by_status += 1;
                                    "unavailable_or_excluded"
                                }
                            };
                            let refusal = policy::refused(x);
                            if let Some(&last) = declined.get(&p) {
                                s.after_no += 1;
                                s.refused_again += usize::from(refusal);
                                s.inside_pause += usize::from(day - last < 30 && (x.ok || refusal));
                                selected.entry("after_refusal").or_insert(p);
                            }
                            if !legacy {
                                if x.ok || refusal {
                                    ensure!(day >= tr.pause_until, "violated pause {seed} {seq}");
                                }
                                if x.ok {
                                    ensure!(
                                        idx == 0 && gate.is_ok() && policy::safe(&w, a, b, *at)
                                    );
                                    ensure!(options.unwrap().frequency != Frequency::Off);
                                    ensure!(!options.unwrap().different_only || a.sex != b.sex);
                                }
                                if gate == Err(policy::DECLINED) {
                                    ensure!(refusal && !x.ok);
                                }
                            }
                            if x.ok {
                                ensure!(x.effects.iter().any(|(person,d)|person==id && matches!(d,Delta::Couple{with,status:Marital::Dating} if *with==who)));
                                s.accepted += 1;
                                if paired.insert(p) {
                                    s.same += usize::from(a.sex == b.sex);
                                }
                                people.extend([*id, who]);
                                declined.remove(&p);
                                if repeats.contains(&p) {
                                    s.accepted_after_joint += 1;
                                    selected.entry("together_after_shared").or_insert(p);
                                }
                                selected.entry("together").or_insert(p);
                            } else if refusal {
                                s.refusals += 1;
                                s.judge_no += usize::from(gate.is_ok());
                                declined.insert(p, day);
                                selected
                                    .entry(if repeats.contains(&p) {
                                        "declined_after_shared"
                                    } else {
                                        "declined"
                                    })
                                    .or_insert(p);
                            } else {
                                s.blocked += 1;
                            }
                            trace.entry(p).or_default().push(json!({
                                "seq":seq,"at":at.date_string(),"by":id,"kind":"date","gate":stage,
                                "sender_barrier":w.relationships.obstacle(a,b,*at).map(|x|format!("{x:?}")),
                                "recipient_barrier":w.relationships.obstacle(b,a,*at).map(|x|format!("{x:?}")),
                                "status":if x.ok{"accepted"}else if refusal{"declined"}else{"blocked"},
                                "contact":tr, "same_district":a.district==b.district,
                                "own_interest":format!("{:?}",w.relationships.choice(*id).interest),
                                "other_interest":format!("{:?}",w.relationships.choice(who).interest),
                                "closeness":[a.relations.get(&who),b.relations.get(id)],"note":x.note
                            }));
                        }
                        Primitive::Propose { .. } => {
                            if x.ok {
                                s.marriages += 1;
                                if !legacy {
                                    ensure!(
                                        policy::gate(&w, a, &x.primitive, *at, &mut batch).is_ok()
                                    );
                                }
                            }
                        }
                        _ => {}
                    }
                    for (rid, d) in &x.effects {
                        if let Delta::Uncouple { with } = d {
                            s.splits += 1;
                            let p = key(*rid, *with);
                            trace
                                .entry(p)
                                .or_default()
                                .push(json!({"seq":seq,"at":at.date_string(),"kind":"split"}));
                            selected.entry("split").or_insert(p);
                        }
                        if matches!(d, Delta::Couple { .. }) {
                            ensure!(x.ok);
                        }
                    }
                }
            }
            _ => {}
        }
        w.apply(*at, e);
        if let Event::ActionResolved { id, actions, .. } = e {
            for x in actions {
                for p in policy::exchanges(x) {
                    if w.relationships.track(p.0, p.1).dates >= 2 {
                        seen.insert(p);
                    }
                    if !matches!(x.primitive,Primitive::Meet{who,..} if key(*id,who)==p) {
                        continue;
                    }
                    let (a, b) = (&w.residents[&p.0], &w.residents[&p.1]);
                    if w.relationships.track(p.0, p.1).dates >= 2
                        && a.partner != Some(b.id)
                        && policy::safe(&w, a, b, *at)
                        && a.relations.get(&b.id).is_some_and(|d| *d >= 0.1)
                        && b.relations.get(&a.id).is_some_and(|d| *d >= 0.1)
                    {
                        friends.insert(p);
                        if w.relationships.choice(a.id).likes(b.sex)
                            != w.relationships.choice(b.id).likes(a.sex)
                        {
                            asym.insert(p);
                            selected.entry("asymmetric_friendship").or_insert(p);
                        }
                        if declined.get(&p).is_some_and(|last| day > *last) {
                            later.insert(p);
                            selected.entry("friends_after_refusal").or_insert(p);
                        }
                    }
                }
            }
        }
    }
    w.now = sim.world.now;
    ensure!(w.digest() == sim.world.digest());
    if !legacy {
        ensure!(w.relationships == sim.world.relationships);
    }
    for r in w.residents.values().filter(|r| r.alive) {
        let alone = w.relationships.choice(r.id).interest == Interest::Alone;
        s.alive += 1;
        s.negative_wallets += usize::from(r.cash_minor < 0);
        s.alone += usize::from(alone);
        if let Some(p) = r.partner {
            let b = &w.residents[&p];
            ensure!(
                b.alive
                    && b.partner == Some(r.id)
                    && b.marital == r.marital
                    && b.partner_since == r.partner_since
            );
            s.paired += 1;
            s.alone_paired += usize::from(alone);
        } else {
            ensure!(!r.marital.paired());
        }
    }
    s.friends = friends.len();
    s.asymmetric_friends = asym.len();
    s.friends_after_no = later.len();
    s.repeat_contacts = seen.len();
    s.joint_pairs = joint
        .keys()
        .map(|(pair, _)| pair)
        .collect::<BTreeSet<_>>()
        .len();
    s.repeat_joint = repeats.len();
    s.pairs = paired.len();
    s.unique_people = people.len();
    ensure!(s.asks == s.accepted + s.refusals + s.blocked);
    ensure!(s.asks == s.denied_by_status + s.not_ready + s.partial + s.mutual);
    if !legacy {
        ensure!(s.alone_paired == 0 && s.inside_pause == 0 && s.accepted <= s.mutual);
    }
    let mut stories = BTreeMap::new();
    for (kind, p) in selected {
        stories.insert(kind, json!({"pair":p,"events":trace[&p]}));
    }
    drop(sim);
    if split > 0 {
        std::fs::remove_file(db)?;
    }
    Ok(
        json!({"seed":seed,"n":n,"days":days,"arm":arm,"initial":initial,"digest":digest,"journal":journal,"metrics":s,"stories":stories}),
    )
}

fn main() -> Result<()> {
    for line in io::stdin().lock().lines() {
        let line = line?;
        let f: Vec<_> = line.split_whitespace().collect();
        let [seed, n, days, arm, split] = f[..] else {
            bail!("seed n days arm stop-day (0 = continuous)")
        };
        println!(
            "{}",
            measure(
                seed.parse()?,
                n.parse()?,
                days.parse()?,
                arm,
                split.parse()?
            )?
        );
    }
    Ok(())
}
