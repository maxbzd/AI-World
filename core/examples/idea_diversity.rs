//! Теневые пары одного решения. Мир и журнал создаются заново в памяти.
use aiworld_core::{
    events::Event,
    initiatives::{self, Action, Record, Stage, Track},
    life,
    mind::{Brain, CacheMode, ResidentView},
    mock::MockMind,
    model::{Delta, Primitive, ResidentId},
    pack::Pack,
    rng::{Rng, fnv1a},
    sim::Sim,
    time::{MIN_PER_WEEK, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path};

#[path = "../../lab/idea_diversity/v2.rs"]
mod v2;

#[derive(Deserialize)]
struct Local {
    id: String,
    city: String,
    available_year: i32,
    problem: String,
    game: Conditions,
}
#[derive(Deserialize)]
struct Conditions {
    skills: Vec<String>,
    constraints: String,
}

#[derive(Debug)]
struct Method {
    family: &'static str,
    field: &'static str,
    title: &'static str,
    step: &'static str,
    stop: &'static str,
}

struct Library {
    local: Vec<Local>,
    common: BTreeMap<&'static str, Vec<Method>>,
    city: BTreeMap<&'static str, Vec<Method>>,
}

fn methods(src: &'static str) -> BTreeMap<&'static str, Vec<Method>> {
    let mut out = BTreeMap::new();
    let mut key = "";
    for line in src.lines().filter(|s| !s.is_empty() && !s.starts_with('#')) {
        if let Some(k) = line.strip_prefix('[').and_then(|s| s.strip_suffix(']')) {
            assert!(out.insert(k, Vec::new()).is_none());
            key = k;
            continue;
        }
        let cols = line.split('|').collect::<Vec<_>>();
        let [family, field, title, step, stop] = cols[..] else {
            panic!("Неверное описание: {line}")
        };
        assert!(cols.iter().all(|s| !s.trim().is_empty()));
        let entries = out.get_mut(key).unwrap();
        assert!(
            entries.iter().all(|m: &Method| m.family != family),
            "Семья уже есть: {key} {family}"
        );
        entries.push(Method {
            family,
            field,
            title,
            step,
            stop,
        });
    }
    out
}

impl Library {
    fn load() -> Self {
        let local = include_str!("../../data/initiative-needs/needs.jsonl")
            .lines()
            .filter(|s| !s.trim().is_empty())
            .map(|s| serde_json::from_str(s).expect("карточка нужды"))
            .collect();
        Self {
            local,
            common: methods(include_str!("../../lab/idea_diversity/methods.txt")),
            city: methods(include_str!("../../lab/idea_diversity/local.txt")),
        }
    }

    // Та же граница город/год, что в initiative_runtime::local.
    // Карточка из другого города, будущего или неизвестное условие не получает подмену.
    fn visible(&self, v: &ResidentView, at: SimTime, need: &str) -> Option<(&[Method], &str)> {
        if let Some(m) = self.common.get(need) {
            return Some((m, ""));
        }
        let item = self
            .local
            .iter()
            .find(|n| n.city == v.city && n.available_year <= at.ymd().0 && n.problem == need)?;
        let methods = self.city.get(item.id.as_str())?;
        if methods
            .iter()
            .any(|m| !item.game.skills.iter().any(|f| f == m.field))
        {
            return None;
        }
        Some((methods, &item.game.constraints))
    }
}

impl Method {
    fn describe(&self, track: Track, constraints: &str) -> String {
        let test = match track {
            Track::Research => "Сравнить с контролем.",
            Track::Civic => "Замер до и после.",
            Track::Venture => "Сверить с обычной услугой.",
            Track::Art => "Показ: сравнить до/после.",
        };
        let method = format!("{}. {test} Стоп: {}.", self.step, self.stop);
        if constraints.is_empty() {
            method
        } else {
            format!("{method} {constraints}")
        }
    }
}

// Ни мира, ни истории других авторов, ни поля «будущий исход» на этом входе нет.
struct Situation<'a> {
    view: &'a ResidentView,
    at: SimTime,
    need: &'a str,
    track: Track,
    invite: Option<ResidentId>,
    practice: BTreeMap<&'a str, f32>,
}

impl Situation<'_> {
    fn score(&self, m: &Method) -> f64 {
        let v = self.view;
        let fit = v
            .job
            .as_deref()
            .is_some_and(|job| life::profession_field(job) == m.field);
        let practice = self.practice.get(m.field).copied().unwrap_or_default();
        let mut learned = false;
        for c in v
            .initiatives
            .iter()
            .filter(|c| c.created <= c.updated && c.updated <= self.at)
        {
            if c.need == self.need && c.method.starts_with(m.step) {
                return 0.0;
            }
            let own = c.owner == v.id || c.partner == Some(v.id);
            if c.stage == Stage::Published
                && (own || v.sources.contains(&c.id))
                && c.field == m.field
            {
                learned = true;
            }
        }
        1.0 + if fit {
            1.0 + f64::from(v.skill.clamp(0., 100.)) / 100.
        } else {
            0.
        } + f64::from(practice.clamp(0., 100.)) / 25.0
            + if learned { 2.0 } else { 0. }
    }

    fn propose(&self, lib: &Library, rng: &mut Rng) -> Result<Action, &'static str> {
        let v = self.view;
        if v.age < 18
            || v.date != self.at.date_string()
            || !v.skill.is_finite()
            || !v.energy.is_finite()
            || v.energy <= 0.0
        {
            return Err("нет готовности");
        }
        // Это консервативный ориентир на первую работу, не цена предложения и не списание.
        let reserve = match self.track {
            Track::Venture => 80.,
            Track::Research => 120.,
            Track::Art => 20.,
            Track::Civic => 0.,
        };
        if !v.cash_uah.is_finite() || v.cash_uah < reserve {
            return Err("нет резерва");
        }
        let (pool, constraints) = lib
            .visible(v, self.at, self.need)
            .ok_or("нет видимой задачи")?;
        let weights: Vec<_> = pool.iter().map(|m| self.score(m)).collect();
        if !weights.iter().any(|w| *w > 0.) {
            return Err("варианты уже видны");
        }
        let m = &pool[rng.weighted(&weights)];
        let method = m.describe(self.track, constraints);
        if method.chars().count() > 240 {
            return Err("условия не помещаются");
        }
        // Владение полем усиливает способ, но ещё не доказывает заимствование.
        Ok(Action::Propose {
            title: m.title.into(),
            need: self.need.into(),
            method,
            field: m.field.into(),
            track: self.track,
            parent: None,
            invite: self.invite,
        })
    }
}

// Три недавних навыка (граница life::context); без сырых записей и чужих навыков.
fn practice(w: &World, id: ResidentId, t: SimTime) -> BTreeMap<&str, f32> {
    let mut levels = BTreeMap::new();
    if let Some(path) = w.paths.get(&id) {
        for e in path
            .history
            .iter()
            .rev()
            .filter(|e| e.at <= t && !e.subject.is_empty())
        {
            let field = e.subject.as_str();
            if path.skills.get(field).is_some_and(|s| s.at > t) {
                continue;
            }
            let level = if path.skills.get(field).is_some_and(|s| s.minutes > 0) {
                life::effective(w, &w.residents[&id], field, t)
            } else {
                0.0
            };
            levels.insert(field, level);
            if levels.len() == 3 {
                break;
            }
        }
    }
    levels
}

pub fn judge(w: &World, id: ResidentId, t: SimTime, a: &Action) -> Result<Option<&'static str>> {
    match initiatives::resolve(w, id, t, w.residents[&id].cash_minor, a) {
        Err(e) => Ok(Some(e)),
        Ok(r) => {
            ensure!(r.ok && r.minutes == 30 && r.price.is_none());
            // Propose разрешает только создание наброска и трату энергии.
            // Одной проверки net cash недостаточно: два перевода могут
            // компенсироваться арифметически, оставаясь побочным эффектом.
            let [
                (
                    one,
                    Delta::Stat {
                        stat: aiworld_core::model::Stat::Energy,
                        d,
                    },
                ),
                (two, Delta::Initiative { record }),
            ] = r.effects.as_slice()
            else {
                anyhow::bail!("Посторонние эффекты предложения");
            };
            ensure!(*one == id && *two == id && *d == -3.);
            ensure!(matches!(record.as_ref(),Record::Save{card,step:None}
                if card.owner==id && card.created==t && card.stage==Stage::Draft
                    && card.users==0 && card.attempts==0));
            Ok(None)
        }
    }
}

#[cfg(test)]
fn run(lib: &Library, seed: u64, people: u32, weeks: u32) -> Result<Value> {
    run_ex(lib, None, seed, people, weeks)
}

fn run_ex(
    lib: &Library,
    policy: Option<&v2::Policy>,
    seed: u64,
    people: u32,
    weeks: u32,
) -> Result<Value> {
    let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let mut sim = Sim::create(
        Path::new(":memory:"),
        Pack::load(&pack)?,
        seed,
        people,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let initial = sim.world.digest();
    let until = sim.world.now.plus_minutes(i64::from(weeks) * MIN_PER_WEEK);
    sim.run_until(until)?;
    let mut replay = World::default();
    let mut rows = Vec::new();
    let mut accepted = 0;
    for (at, event) in sim.store.load_events()? {
        if let Event::ActionResolved { id, actions, .. } = &event {
            for a in actions {
                let Primitive::Initiative {
                    action:
                        old @ Action::Propose {
                            need,
                            track,
                            invite,
                            ..
                        },
                } = &a.primitive
                else {
                    continue;
                };
                ensure!(actions.len() == 1, "ожидалось отдельное предложение");
                let mut v = replay.view(*id, at);
                ensure!(v.age >= 18 && !replay.residents[id].real);
                // Зеркало закрытого recall_work: максимум две свои законченные работы.
                v.initiatives.extend(
                    replay
                        .initiatives
                        .personal(*id)
                        .map(|i| &i.card)
                        .filter(|c| {
                            matches!(c.stage, Stage::Published | Stage::Stopped)
                                && c.updated <= at
                                && (c.owner == *id || c.partner == Some(*id))
                        })
                        .take(2)
                        .cloned(),
                );
                let situation = Situation {
                    view: &v,
                    at,
                    need,
                    track: *track,
                    invite: *invite,
                    practice: practice(&replay, *id, at),
                };
                let mut rng =
                    Rng::keyed(seed, &[u64::from(*id), at.0 as u64, fnv1a(need.as_bytes())]);
                let choice = situation.propose(lib, &mut rng);
                let old_error = judge(&replay, *id, at, old)?;
                ensure!(
                    old_error.is_none() == a.ok,
                    "вердикты A не совпали: {seed} {id} {old_error:?}"
                );
                accepted += usize::from(a.ok);
                let error = match &choice {
                    Ok(b) => judge(&replay, *id, at, b)?,
                    Err(_) => None,
                };
                let mut row = json!({"id":rows.len()+1,"created":at,"owner":id,"city":v.city,
                    "a":old,"a_error":old_error,"b":choice.as_ref().ok(),"b_error":error,"pass":choice.err()});
                if let Some(p) = policy {
                    row["balanced"] =
                        p.outcome(lib, &situation, seed, old, old_error, &replay, true)?;
                    row["flat"] =
                        p.outcome(lib, &situation, seed, old, old_error, &replay, false)?;
                }
                rows.push(row);
            }
        }
        // Единственная запись в копию мира — исходное событие, даже если B лучше.
        replay.apply(at, &event);
    }
    let digest = sim.world.digest();
    ensure!(
        replay.digest() == digest && accepted == sim.world.initiatives.items.len(),
        "расхождение с журналом {seed}"
    );
    let mut w = json!({"seed":seed,"people":people,"weeks":weeks,"initial":initial,"digest":digest,"until":until,"rows":rows});
    if policy.is_some() {
        w["schema"] = json!("idea-diversity/v2");
        w["pack"] = json!("kyiv-2019");
    }
    Ok(w)
}

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 17101)]
    seed: u64,
    #[arg(long,default_value_t=12,value_parser=clap::value_parser!(u32).range(1..=100))]
    worlds: u32,
    #[arg(long,default_value_t=52,value_parser=clap::value_parser!(u32).range(1..=104))]
    weeks: u32,
    /// Сохранить также две версии второй итерации и диагностические свидетельства.
    #[arg(long)]
    v2: bool,
}

fn main() -> Result<()> {
    let args = Args::parse();
    let library = Library::load();
    let revised = args.v2.then(|| v2::Policy::load(&library)).transpose()?;
    for n in 0..args.worlds {
        let seed = args
            .seed
            .checked_add(n.into())
            .ok_or_else(|| anyhow::anyhow!("seed"))?;
        println!(
            "{}",
            run_ex(
                &library,
                revised.as_ref(),
                seed,
                [12, 24, 48][n as usize % 3],
                args.weeks
            )?
        );
    }
    Ok(())
}

#[cfg(test)]
#[path = "../../lab/idea_diversity/tests.rs"]
mod tests;

// №18: reuse the frozen policy for replay and live comparisons without a
// second implementation. A Mind has no access to the world's private paths.
pub fn b2(
    replay: Option<&World>,
    v: &ResidentView,
    at: SimTime,
    seed: u64,
    old: &Action,
) -> Result<Action, &'static str> {
    static REF: std::sync::OnceLock<(Library, v2::Policy)> = std::sync::OnceLock::new();
    let (lib, policy) = REF.get_or_init(|| {
        let lib = Library::load();
        let policy = v2::Policy::load(&lib).expect("checked B2 library");
        (lib, policy)
    });
    let Action::Propose {
        need,
        track,
        invite,
        parent: None,
        ..
    } = old
    else {
        return Ok(old.clone());
    };
    let s = Situation {
        view: v,
        at,
        need,
        track: *track,
        invite: *invite,
        practice: replay.map_or_else(BTreeMap::new, |w| practice(w, v.id, at)),
    };
    let mut rng = Rng::keyed(seed, &[v.id.into(), at.0 as u64, fnv1a(need.as_bytes())]);
    policy
        .suggest(lib, &s, &mut rng, true)
        .map(|(action, _)| action)
}
