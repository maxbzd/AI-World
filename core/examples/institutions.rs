//! Paired local experiment. Only the generator knows the roster and the seed;
//! each choice sees the resident's own view and an independent keyed preference.
//! Existing player saves are never opened. --save is a new, synthetic database.
use aiworld_core::{
    mind::{Brain, CacheMode, ResidentView},
    mock::MockMind,
    model::{GodOp, Primitive, ResidentId as Id},
    pack::Pack,
    rng::Rng,
    sim::Sim,
    society::{
        Action::{self, *},
        Funding, Outcome, Phase,
    },
};
use anyhow::{Result, ensure};
use clap::{Parser, ValueEnum};
use serde::Serialize;
use std::{
    fs,
    path::{Path, PathBuf},
};

const WORKER: Id = 7;
const PRICE: u32 = 300;

#[derive(Parser)]
struct Args {
    #[arg(value_enum)]
    series: Series,
    #[arg(long, default_value_t = 2001)]
    seed: u64,
    #[arg(long, default_value_t = 12, value_parser = clap::value_parser!(u32).range(8..=512))]
    size: u32,
    #[arg(long, value_enum, default_value = "open")]
    mode: Mode,
    #[arg(long)]
    save: Option<PathBuf>,
}
#[derive(Clone, Copy, PartialEq, ValueEnum)]
enum Series {
    Dev,
    Holdout,
    One,
    Life,
    Probe,
}
#[derive(Clone, Copy, PartialEq, ValueEnum, Serialize)]
enum Mode {
    Post,
    Author,
    Open,
}

#[derive(Default, Serialize)]
struct Measures {
    joined: usize,
    refused: usize,
    left: usize,
    requests: usize,
    author: Option<Id>,
    yes: Vec<Id>,
    no: Vec<Id>,
    decisive: Vec<Id>,
    published: bool,
    sponsor: Option<Id>,
    accepted: bool,
    deliveries: usize,
    prep_minutes: i64,
    paid_uah: u32,
    visits: Vec<Id>,
    rejected_actions: usize,
}
struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}

fn initial(db: &Path, seed: u64, n: u32) -> Result<Sim> {
    let mut s = Sim::create(db, pack()?, seed, n, brain())?;
    // Controlled local network, not a claim about spontaneous association rates.
    s.god(
        (1..=WORKER).collect(),
        vec![
            GodOp::SetAge { years: 30 },
            GodOp::SetStat {
                stat: "energy".into(),
                value: 85.,
            },
        ],
        "",
    )?;
    for i in 1..WORKER {
        let cash = Rng::keyed(seed, &[0, i as u64]).range(400, 3000) as f64;
        s.god(
            vec![i],
            vec![
                GodOp::SetCash { uah: cash },
                GodOp::SetRelation {
                    with: WORKER,
                    value: 0.55,
                },
            ],
            "",
        )?;
        if i != 1 {
            s.god(
                vec![1],
                vec![GodOp::SetRelation {
                    with: i,
                    value: 0.65,
                }],
                "",
            )?;
        }
    }
    Ok(s)
}

struct Choice<'a> {
    seed: u64,
    v: &'a ResidentView,
}
impl Choice<'_> {
    fn willing(&self, stage: u64, p: f64) -> bool {
        Rng::keyed(self.seed, &[self.v.id as u64, stage]).chance(p)
    }
    fn interested(&self) -> bool {
        self.willing(1, 0.43 + 0.42 * self.v.traits.openness as f64)
    }
    fn join(&self) -> bool {
        self.willing(2, 0.65 + 0.3 * self.v.traits.extraversion as f64)
    }
    fn leave(&self) -> bool {
        self.willing(3, 0.13 * (1. - self.v.traits.agreeableness as f64))
    }
    fn vote(&self) -> Option<bool> {
        let benefit = if self.interested() { 0.7 } else { 0.2 };
        self.willing(4, 0.94)
            .then(|| self.willing(5, benefit + 0.26 * self.v.traits.agreeableness as f64))
    }
    fn sponsor(&self) -> bool {
        self.v.age >= 18
            && self.v.cash_uah >= PRICE as f64 + 600.
            && self.willing(6, 0.25 + 0.5 * self.v.traits.conscientiousness as f64)
    }
    fn decide_work(&self) -> Option<Action> {
        let d = &self.v.society.orders.first()?.deal;
        let deal = d.id;
        match d.phase {
            Phase::Offered if d.worker == self.v.id => {
                if !self.willing(7, 0.9) {
                    return Some(Cancel { deal });
                }
                if d.terms().days < 7 && self.willing(8, 0.3) {
                    return Some(Counter {
                        deal,
                        fee: d.terms().fee,
                        days: 10,
                    });
                }
                Some(Accept { deal })
            }
            Phase::Offered if d.terms().author != self.v.id => Some(
                if d.terms().fee <= PRICE && d.terms().days <= 10 && self.sponsor() {
                    Accept { deal }
                } else {
                    Cancel { deal }
                },
            ),
            Phase::Working
                if d.worker == self.v.id
                    && self.v.energy >= 25.
                    && self.willing(9, 0.75 + 0.23 * self.v.traits.conscientiousness as f64) =>
            {
                Some(Deliver {
                    deal,
                    text: format!(
                        "03 18:00;12 19:30;24 {}:00",
                        if self.willing(10, 0.5) { 20 } else { 21 }
                    ),
                })
            }
            Phase::Delivered
                if d.buyer == self.v.id
                    && d.result.is_some()
                    && d.terms().fee as f64 <= self.v.cash_uah
                    && self.willing(11, 0.85) =>
            {
                Some(Pay { deal })
            }
            _ => None,
        }
    }
    fn attend(&self) -> bool {
        self.v.energy >= 20. && self.willing(12, if self.interested() { 0.72 } else { 0.2 })
    }
}

fn social(action: Action) -> Primitive {
    Primitive::Society { action }
}
fn act(s: &mut Sim, m: &mut Measures, id: Id, p: Primitive) -> Result<bool> {
    let work = matches!(
        p,
        Primitive::Society {
            action: Deliver { .. }
        }
    );
    let pay = matches!(p, Primitive::Society { action: Pay { .. } });
    let before = (
        s.world.residents[&id].cash_minor,
        s.world.residents[&WORKER].cash_minor,
    );
    let a = s
        .act_now(id, "Вечерний кружок", vec![p], s.world.now)?
        .remove(0);
    if !a.ok {
        m.rejected_actions += 1;
    }
    let price = if pay && a.ok { PRICE as i64 * 100 } else { 0 };
    ensure!(before.0 - s.world.residents[&id].cash_minor == price);
    ensure!(s.world.residents[&WORKER].cash_minor - before.1 == price);
    if work && a.ok {
        ensure!(a.minutes >= 60);
        m.prep_minutes += 60;
    }
    Ok(a.ok)
}

fn simulate(s: &mut Sim, seed: u64, mode: Mode) -> Result<Measures> {
    let mut m = Measures::default();
    let view = |s: &Sim, id| s.world.view(id, s.world.now);
    let choice = |s: &Sim, id, f: fn(&Choice) -> bool| {
        f(&Choice {
            seed,
            v: &view(s, id),
        })
    };
    let group = 1;
    ensure!(act(
        s,
        &mut m,
        1,
        social(Found {
            name: "Соседи после смены".into(),
            mission: "Дневные встречи подходят не всем. Нужны вечерние занятия.".into(),
        })
    )?);
    let mut members = vec![1];
    for to in 2..WORKER {
        ensure!(act(s, &mut m, 1, social(Invite { group, to }))?);
        let join = choice(s, to, |p| p.join());
        let reply = if join {
            Primitive::JoinGroup { group }
        } else {
            social(Decline { group })
        };
        ensure!(act(s, &mut m, to, reply)?);
        if join {
            members.push(to);
        } else {
            m.refused += 1;
        }
    }
    m.joined = members.len();
    // Stable exogenous order, not founder-first. Same preferences and
    // opportunities across arms; never draw again until a better vote appears.
    members.sort_by_key(|&id| Rng::keyed(seed, &[id as u64, 13]).next_u64());
    let mut requesters = vec![];
    for &id in &members {
        if choice(s, id, |p| p.leave()) {
            ensure!(act(s, &mut m, id, Primitive::LeaveGroup { group })?);
            m.left += 1;
        } else if choice(s, id, |p| p.interested()) {
            requesters.push(id);
            if mode != Mode::Post {
                ensure!(act(s, &mut m, id, social(EveningNeed { group }))?);
            }
        }
    }
    m.requests = requesters.len();
    if requesters.len() >= 2 {
        let author = requesters[0];
        m.author = Some(author);
        let motion = match mode {
            Mode::Post => Motion{group,text:"Дневные встречи подходят не всем. Предлагаем заказать расписание трёх вечерних занятий на месяц после оплаты.".into()},
            Mode::Author => EveningMotion{group,funding:Funding::Author},
            Mode::Open => EveningMotion{group,funding:Funding::Open},
        };
        ensure!(act(s, &mut m, author, social(motion))?);
        m.yes.push(author);
        for &id in &members {
            let v = view(s, id);
            if v.society
                .councils
                .iter()
                .any(|c| c.group == group && c.can_vote)
                && let Some(yes) = (Choice { seed, v: &v }).vote()
            {
                ensure!(act(s, &mut m, id, social(Vote { group, yes }))?);
                if yes {
                    m.yes.push(id);
                } else {
                    m.no.push(id);
                }
            }
        }
        let c = view(s, author).society.councils.remove(0);
        ensure!(c.yes == m.yes.len() && c.no == m.no.len());
        if c.outcome == Some(Outcome::Approved) {
            if c.yes == c.required {
                m.decisive = m.yes.clone();
            }
            m.published = act(s, &mut m, author, social(Publish { group }))?;
        }
        if m.published && mode != Mode::Post {
            for &id in &members {
                let v = view(s, id);
                let Some(p) = v.society.evenings.first() else {
                    continue;
                };
                if p.can_commission
                    && (Choice { seed, v: &v }).sponsor()
                    && act(
                        s,
                        &mut m,
                        id,
                        social(Commission {
                            plan: p.plan,
                            to: WORKER,
                            fee: PRICE,
                            days: 5,
                        }),
                    )?
                {
                    m.sponsor = Some(id);
                    break;
                }
            }
            if let Some(buyer) = m.sponsor {
                for actor in [WORKER, buyer, WORKER, buyer] {
                    let v = view(s, actor);
                    if let Some(a) = (Choice { seed, v: &v }).decide_work() {
                        act(s, &mut m, actor, social(a))?;
                    }
                }
            }
            let p = view(s, author).society.evenings.remove(0);
            m.accepted = p.accepted.is_some();
            m.deliveries = p.deliveries.len();
            ensure!(p.sponsor == m.sponsor && m.prep_minutes == 60 * m.deliveries as i64);
            if p.paid.is_some() {
                ensure!(p.phase == Some(Phase::Paid) && m.deliveries == 1 && p.slots.len() == 3);
                m.paid_uah = p.fee.unwrap();
            }
        }
    }
    // Real scheduler, living costs, work, messages and other residents. No
    // hand-edited dates. Observe only the first session, not a whole term.
    let first = s
        .world
        .now
        .next_monthly(1, 0)
        .plus_days(2)
        .plus_minutes(18 * 60);
    s.run_until(first)?;
    for id in members {
        let v = view(s, id);
        if let Some(p) = v.society.evenings.first()
            && !p.left
            && !p.dissolved
            && p.slots.first() == Some(&first.to_string())
            && (Choice { seed, v: &v }).attend()
            && act(s, &mut m, id, social(EveningSession { plan: p.plan }))?
        {
            m.visits.push(id);
        }
    }
    ensure!(m.visits.is_empty() || m.paid_uah == PRICE);
    Ok(m)
}

fn trial(seed: u64, n: u32, modes: &[Mode], save: Option<&Path>) -> Result<()> {
    let path = std::env::temp_dir().join(format!("aiworld-evening-{}-{seed}", std::process::id()));
    fs::create_dir(&path)?;
    let scratch = Scratch(path);
    let base = initial(&scratch.0.join("base.db"), seed, n)?;
    let digest = base.world.digest();
    let mut same = None;
    for &mode in modes {
        let db = scratch.0.join("fork.db");
        base.fork(&db, None)?;
        let mut s = Sim::open(&db, pack()?, brain())?;
        ensure!(s.world.digest() == digest);
        let m = simulate(&mut s, seed, mode)?;
        let common = (
            m.joined,
            m.requests,
            m.left,
            m.author,
            m.yes.clone(),
            m.no.clone(),
            m.published,
        );
        ensure!(same.get_or_insert(common.clone()) == &common);
        let final_hash = s.world.digest();
        drop(s);
        let replay = Sim::open(&db, pack()?, brain())?;
        ensure!(replay.world.digest() == final_hash, "replay failed: {seed}");
        if let Some(out) = save {
            replay.fork(out, None)?;
        }
        drop(replay);
        fs::remove_file(db)?;
        println!(
            "{}",
            serde_json::json!({"size":n,"seed":seed,"mode":mode,"initial":format!("{digest:016x}"),
            "final":format!("{final_hash:016x}"),"m":m})
        );
    }
    Ok(())
}
// In contrast to the controlled opportunities above, give the stock scheduler
// just a club and invitations. No forced joins, votes, work or meeting wake-ups.
fn life(args: &Args) -> Result<()> {
    let path = std::env::temp_dir().join(format!(
        "aiworld-evening-life-{}-{}",
        std::process::id(),
        args.seed
    ));
    fs::create_dir(&path)?;
    let scratch = Scratch(path);
    let db = scratch.0.join("life.db");
    let mut s = initial(&db, args.seed, args.size)?;
    let mut m = Measures::default();
    ensure!(act(
        &mut s,
        &mut m,
        1,
        social(Found {
            name: "Соседи после смены".into(),
            mission: "Встречи по вечерам для тех, кто днём на работе.".into()
        })
    )?);
    for to in 2..WORKER {
        ensure!(act(&mut s, &mut m, 1, social(Invite { group: 1, to }))?);
    }
    let before = scratch.0.join("before.db");
    if args.series == Series::Probe {
        s.fork(&before, None)?;
    }
    s.run_until(s.world.now.plus_days(90))?;
    let hash = s.world.digest();
    drop(s);
    let replay = Sim::open(&db, pack()?, brain())?;
    ensure!(replay.world.digest() == hash);
    if args.series == Series::Probe {
        return probe(args, &replay, &before, &scratch.0);
    }
    let w = &replay.world;
    let mut plans = std::collections::BTreeMap::new();
    for id in w.residents.keys() {
        for p in w.society.view(w, *id, w.now, true).evenings {
            plans
                .entry(p.plan)
                .or_insert((p.requests, p.yes, p.no, p.sponsor, p.phase, p.visits));
        }
    }
    if let Some(out) = &args.save {
        replay.fork(out, None)?;
    }
    println!(
        "{}",
        serde_json::json!({"seed":args.seed,"plans":plans,
        "members":w.groups.get(&1).map(|g|g.members.len()),"final":format!("{hash:016x}")})
    );
    Ok(())
}

// Diagnose the absence of visits without modifying the life series. First
// measure real decision opportunities and journal entries. Re-run from a
// pre-simulation fork up to each slot; any voluntary intervention happens only
// on a second fork, never on the reference trajectory.
fn probe(args: &Args, baseline: &Sim, before: &Path, dir: &Path) -> Result<()> {
    use aiworld_core::{events::Event, model::WakeReason, time::SimTime};
    let mut slots = std::collections::BTreeSet::new();
    let w = &baseline.world;
    for &id in w.residents.keys() {
        for p in w.society.view(w, id, w.now, true).evenings {
            for date in &p.slots {
                let (ymd, hm) = date
                    .split_once(' ')
                    .ok_or_else(|| anyhow::anyhow!("slot timestamp"))?;
                let (h, m) = hm
                    .split_once(':')
                    .ok_or_else(|| anyhow::anyhow!("slot time"))?;
                let t = SimTime::parse(ymd)
                    .ok_or_else(|| anyhow::anyhow!("slot date"))?
                    .plus_minutes(60 * h.parse::<i64>()? + m.parse::<i64>()?);
                if t <= w.now {
                    slots.insert((t, p.plan));
                }
            }
        }
    }
    let events = baseline.store.load_events()?;
    let mut original = Sim::open(before, pack()?, brain())?;
    let mut windows = vec![];
    let mut branch = None;
    for (at, plan) in slots {
        original.run_until(at)?;
        let world = &original.world;
        let eligible: Vec<_> = world
            .alive_ids()
            .into_iter()
            .filter(|&id| {
                world
                    .view(id, at)
                    .society
                    .evenings
                    .iter()
                    .any(|p| p.plan == plan && p.can_attend)
                    && world
                        .society
                        .validate(
                            world,
                            id,
                            at,
                            world.residents[&id].cash_minor,
                            &EveningSession { plan },
                        )
                        .is_ok()
            })
            .collect();
        let mut weekly = 0;
        let mut any = 0;
        let mut attempts = 0;
        let mut visits = 0;
        for (time, ev) in &events {
            if *time < at || *time > at.plus_minutes(40) {
                continue;
            }
            match ev {
                Event::Reflected { id, reason, .. } if eligible.contains(id) => {
                    any += 1;
                    if *reason == WakeReason::Weekly {
                        weekly += 1;
                    }
                }
                Event::ActionResolved { actions, .. } => {
                    for a in actions {
                        if a.primitive == social(EveningSession { plan }) {
                            attempts += 1;
                            if a.ok {
                                visits += 1;
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        windows.push(
            serde_json::json!({"at":at.to_string(),"plan":plan,"eligible":eligible,
            "reflections":any,"weekly":weekly,"attempts":attempts,"visits":visits}),
        );
        if branch.is_none()
            && let Some(id) = eligible.into_iter().find(|&id| {
                (Choice {
                    seed: args.seed,
                    v: &world.view(id, at),
                })
                .attend()
            })
        {
            let db = dir.join("alternative.db");
            original.fork(&db, None)?;
            let mut alt = Sim::open(&db, pack()?, brain())?;
            ensure!(alt.world.digest() == original.world.digest());
            let p = social(EveningSession { plan });
            let a = alt
                .act_now(id, "Возможность прийти на занятие", vec![p.clone()], at)?
                .remove(0);
            ensure!(a.ok && a.minutes == 20);
            let hash = alt.world.digest();
            drop(alt);
            let check = Sim::open(&db, pack()?, brain())?;
            ensure!(
                check.world.digest() == hash
                    && check
                        .world
                        .view(id, at)
                        .society
                        .evenings
                        .iter()
                        .any(|p| p.plan == plan && !p.can_attend && p.attended > 0)
            );
            ensure!(check.store.load_events()?.iter().any(|(t, e)| *t == at
                && matches!(e,
                Event::ActionResolved{id:who,actions,..} if *who==id && actions.iter()
                    .any(|a|a.ok && a.primitive==p && a.minutes==20))));
            if let Some(out) = &args.save {
                check.fork(out, None)?;
            }
            branch = Some(
                serde_json::json!({"at":at.to_string(),"visitor":id,"plan":plan,
                "minutes":a.minutes,"replay":format!("{hash:016x}")}),
            );
        }
    }
    original.run_until(w.now)?;
    ensure!(
        original.world.digest() == w.digest(),
        "probing changed baseline"
    );
    println!(
        "{}",
        serde_json::json!({"seed":args.seed,"final":format!("{:016x}",w.digest()),
        "windows":windows,"intervention":branch})
    );
    ensure!(
        args.save.is_none() || branch.is_some(),
        "no willing visitor; no file saved"
    );
    Ok(())
}

fn main() -> Result<()> {
    let args = Args::parse();
    if matches!(args.series, Series::Life | Series::Probe) {
        return life(&args);
    }
    ensure!(
        std::env::var_os("AIWORLD_EVENINGS").as_deref() != Some(std::ffi::OsStr::new("open")),
        "unset AIWORLD_EVENINGS for controlled trials"
    );
    if args.series == Series::One {
        return trial(args.seed, args.size, &[args.mode], args.save.as_deref());
    }
    ensure!(args.save.is_none(), "--save only applies to one");
    let series = if args.series == Series::Dev {
        [(12, 2001..=2008), (512, 2101..=2102)]
    } else {
        [(12, 2201..=2240), (512, 2301..=2308)]
    };
    for (n, seeds) in series {
        for seed in seeds {
            trial(seed, n, &[Mode::Post, Mode::Author, Mode::Open], None)?;
        }
    }
    Ok(())
}
