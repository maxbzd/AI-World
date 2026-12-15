//! Offline R6 worker. The launcher supplies a private working directory per lane.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Stat},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    env, io,
    path::Path,
};

const DB: &str = "timeline.db";
const DAYS: i64 = 90;
const PACK: u64 = 0x72b2483360f80273;
fn pack() -> Result<Pack> {
    let p =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../data/world/kyiv-2019"))?;
    ensure!(
        p.hash == PACK && p.start.0 == 0,
        "Ожидается неизменённый пакет R6"
    );
    Ok(p)
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Kind {
    Energy,
    Rent,
    Transit,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Rule {
    kind: Kind,
    cities: Vec<String>,
    start: i64, // one-based, relative to fork
    days: i64,
    #[serde(default)]
    stop: Option<i64>, // last active day (zero disables)
    amount: i32,
    every: i64,
}
impl Rule {
    fn active(&self, day: i64) -> bool {
        day >= self.start
            && day < self.start + self.days
            && self.stop.is_none_or(|n| day <= n)
            && (day - self.start) % self.every == 0
    }
    fn hits(&self, city: &str) -> bool {
        self.cities.is_empty() || self.cities.iter().any(|c| c == city)
    }
    fn validate(&self, p: &Pack) -> Result<()> {
        ensure!(
            (1..=DAYS).contains(&self.start) && (1..=DAYS + 1 - self.start).contains(&self.days),
            "Событие должно поместиться в дни 1–90"
        );
        ensure!(
            self.stop.is_none_or(|n| (0..=DAYS).contains(&n)),
            "Отмена: день 0–90"
        );
        let range = match self.kind {
            Kind::Energy => -12..=12,
            Kind::Rent => -80..=80,
            Kind::Transit => -80..=300,
        };
        ensure!(
            range.contains(&self.amount) && self.amount != 0,
            "Неверная сила закона"
        );
        ensure!(
            self.every == 1 || (self.kind == Kind::Energy && (2..=14).contains(&self.every)),
            "Период 1–14 дней доступен только для энергии"
        );
        ensure!(
            self.cities.len() <= 8
                && self.cities.iter().collect::<BTreeSet<_>>().len() == self.cities.len()
                && self.cities.iter().all(|c| p.city(c).is_some()),
            "Проверьте список городов"
        );
        Ok(())
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Setup {
    seed: u32,
    residents: u32,
    warm: i64,
    rules: Vec<Rule>,
}
impl Setup {
    fn validate(&self, p: &Pack) -> Result<()> {
        ensure!(
            (5..=120).contains(&self.residents),
            "Население: от 5 до 120"
        );
        ensure!(
            (0..=90).contains(&self.warm),
            "Дата развилки: первые 91 день 2019 года"
        );
        ensure!(self.rules.len() <= 6, "Не более шести законов");
        for rule in &self.rules {
            rule.validate(p)?;
        }
        Ok(())
    }
    fn cut(&self) -> SimTime {
        SimTime((self.warm * MIN_PER_DAY - 1).max(0))
    }
    fn marker(&self) -> String {
        format!("r6:{}:{}:{}", self.seed, self.residents, self.warm)
    }
}

// Parameters are rebuilt from the pristine pack, never from yesterday’s multipliers.
fn overlay(p: &mut Pack, base: &Pack, active: &[&Rule]) {
    for (city, orig) in p.migration.cities.iter_mut().zip(&base.migration.cities) {
        let pct = active
            .iter()
            .filter(|r| r.kind == Kind::Rent && r.hits(&city.id))
            .map(|r| r.amount)
            .sum::<i32>()
            .clamp(-80, 80);
        city.rent_level = orig.rent_level * (100 + pct) as f64 / 100.;
        if pct == 0 {
            city.rent_level = orig.rent_level;
        }
    }
    for (road, orig) in p.migration.routes.iter_mut().zip(&base.migration.routes) {
        let pct = active
            .iter()
            .filter(|r| r.kind == Kind::Transit && (r.hits(&road.from) || r.hits(&road.to)))
            .map(|r| r.amount)
            .sum::<i32>()
            .clamp(-80, 300);
        let factor = (100 + pct) as f64 / 100.;
        road.hours = orig.hours * factor;
        road.price_uah_2019 = orig.price_uah_2019 * factor;
    }
}

fn pulse(s: &mut Sim, active: &[&Rule]) -> Result<usize> {
    if !active.iter().any(|r| r.kind == Kind::Energy) {
        return Ok(0);
    }
    let changes: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.alive)
        .filter_map(|person| {
            let d = active
                .iter()
                .filter(|r| r.kind == Kind::Energy && r.hits(&person.city))
                .map(|r| r.amount)
                .sum::<i32>()
                .clamp(-12, 12);
            (d != 0).then_some((person.id, d))
        })
        .collect();
    if changes.is_empty() {
        return Ok(0);
    }
    let at = s.world.now;
    s.store.begin()?;
    for &(id, d) in &changes {
        let e = Event::Effects {
            id,
            cause: "47:ритм".to_owned(),
            effects: vec![(
                id,
                Delta::Stat {
                    stat: Stat::Energy,
                    d: d as f32,
                },
            )],
        };
        s.store.append(at, &e)?;
        s.world.apply(at, &e);
    }
    s.store.commit()?;
    Ok(changes.len())
}

fn hash<T: Serialize>(v: T) -> Result<String> {
    Ok(format!("{:016x}", fnv1a(&serde_json::to_vec(&v)?)))
}

fn snapshot(s: &Sim) -> Result<Value> {
    let w = &s.world;
    ensure!(
        s.store.llm_call_count()? == 0,
        "Лаборатория работает без кэша моделей"
    );
    let alive: Vec<_> = w.residents.values().filter(|r| r.alive).collect();
    let mut cities = BTreeMap::new();
    let mut habits: BTreeMap<&str, usize> = BTreeMap::new();
    let mut access = 0;
    let open: Vec<_> = w
        .businesses
        .values()
        .filter(|b| b.open && !b.products.is_empty())
        .collect();
    for r in &alive {
        *cities.entry(&r.city).or_insert(0) += 1;
        if open.iter().any(|b| b.city == r.city) {
            access += 1;
        }
        if let Some(path) = w.paths.get(&r.id) {
            for (_, label) in &path.days {
                if let Some((_, habit)) = label.split_once(" · ") {
                    *habits.entry(habit).or_default() += 1;
                }
            }
        }
    }
    let mut people = BTreeMap::new();
    for (&id, r) in &w.residents {
        people.insert(id,json!({"name":r.name,"city":r.city,"cash":r.cash_minor,"alive":r.alive,
            "age":r.age(w.now),"born":r.born.0,"energy":r.body.energy,"job":r.profession,"partner":r.partner}));
    }
    let commitments: Vec<_> = w
        .residents
        .values()
        .map(|r| {
            (
                r.id,
                &r.loans,
                &r.cases,
                &r.employer,
                &r.studying,
                w.paths.get(&r.id).and_then(|p| p.booking.as_ref()),
            )
        })
        .collect();
    let accounts: Vec<_> = w
        .residents
        .values()
        .map(|r| (r.id, r.cash_minor, r.deposit_minor))
        .collect();
    let treasury: Vec<_> = w
        .businesses
        .values()
        .map(|b| (b.id, b.cash_minor))
        .collect();
    let stats = json!({
        "alive":alive.len(), "cities":cities,
        "jobs":alive.iter().filter(|r|r.wage_minor>0).count(),
        "supply":open.len(), "access":access, "habits":habits,
        "pairs":alive.iter().filter(|r|r.partner.is_some_and(|other|other>r.id)).count(),
        "uses":w.initiatives.items.values().map(|i|i.card.users as u64).sum::<u64>(),
        "cash":alive.iter().map(|r|r.cash_minor).sum::<i64>(),
        "energy":if alive.is_empty(){None}else{Some(alive.iter().map(|r|r.body.energy as f64).sum::<f64>()/alive.len() as f64)}
    });
    Ok(json!({
        "date":w.now.date_string(),"minute":w.now.0,"stats":stats,"people":people,
        "state":format!("{:016x}",w.digest()),"money":hash((accounts,treasury))?,
        "commitments":hash((commitments,&w.agendas,&w.projects,&w.society))?,
        "seq":s.store.event_counts()?.iter().map(|(_,n)|n).sum::<i64>()
    }))
}

fn reopen(cfg: &Setup, path: &Path, expected: &Value) -> Result<Sim> {
    let s = Sim::open_saved(path, pack()?, brain())?;
    ensure!(
        s.store.meta_get("world47")? == Some(cfg.marker()) && snapshot(&s)? == *expected,
        "Повтор не совпал с контрольной точкой"
    );
    Ok(s)
}

fn evolve(cfg: &Setup, path: &Path, with_rules: bool, resume: bool) -> Result<Value> {
    let mut s = Sim::open_saved(path, pack()?, brain())?;
    ensure!(
        s.store.meta_get("world47")? == Some(cfg.marker())
            && s.world.now == cfg.cut()
            && s.world.seed == u64::from(cfg.seed),
        "Неверный или уже проигранный снимок"
    );
    let base = pack()?;
    let mut samples = vec![];
    let mut pulses = 0;
    let mut dates = vec![];
    for day in 1..=DAYS {
        let active: Vec<&Rule> = cfg
            .rules
            .iter()
            .filter(|r| with_rules && r.active(day))
            .collect();
        overlay(&mut s.pack, &base, &active);
        let start = SimTime((cfg.warm + day - 1) * MIN_PER_DAY);
        s.run_until(start)?;
        let n = pulse(&mut s, &active)?;
        pulses += n;
        if !active.is_empty() {
            dates.push(json!([day, active.len(), n]));
        }
        s.run_until(start.plus_minutes(MIN_PER_DAY - 1))?;
        if [1, 7, 30, 90].contains(&day) {
            samples.push(snapshot(&s)?);
        }
        if resume && day == 45 {
            let sample = snapshot(&s)?;
            drop(s);
            s = reopen(cfg, path, &sample)?;
        }
    }
    overlay(&mut s.pack, &base, &[]);
    drop(s);
    reopen(cfg, path, samples.last().unwrap())?;
    Ok(json!({"samples":samples,"pulses":pulses,"active":dates}))
}

fn main() -> Result<()> {
    let cfg: Setup = serde_json::from_reader(io::stdin().lock())?;
    let p = pack()?;
    cfg.validate(&p)?;
    let path = Path::new(DB);
    let v = match env::args().nth(1).as_deref() {
        Some("seed") => {
            ensure!(!path.exists(), "Требуется пустая папка");
            let mut s = Sim::create(path, p, u64::from(cfg.seed), cfg.residents, brain())?;
            s.run_until(cfg.cut())?;
            s.store.meta_set("world47", &cfg.marker())?;
            snapshot(&s)?
        }
        Some("a") => evolve(&cfg, path, false, false)?,
        Some("control") => evolve(&cfg, path, false, true)?,
        Some("b") => evolve(&cfg, path, true, false)?,
        Some("replay") => evolve(&cfg, path, true, true)?,
        _ => bail!("Ожидается команда лаборатории №47"),
    };
    println!("{}", serde_json::to_string(&v)?);
    Ok(())
}

#[cfg(test)]
mod tests;
