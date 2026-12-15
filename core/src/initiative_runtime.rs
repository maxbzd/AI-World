//! Bridges between the research modules and the live simulation.
use crate::{
    discovery::{Action as Science, Domain, Method},
    initiatives::{Action, Stage, Track},
    mind::{ReflectResponse, ResidentView},
    model::{Primitive, ResidentId},
    rng::Rng,
    time::SimTime,
    world::World,
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::OnceLock;

#[derive(Deserialize)]
pub(crate) struct Need {
    pub(crate) id: String,
    pub(crate) city: String,
    pub(crate) available_year: i32,
    topic: String,
    pub(crate) problem: String,
    pub(crate) audience: String,
    source_id: String,
    pub(crate) game: Conditions,
}
#[derive(Deserialize)]
pub(crate) struct Conditions {
    pub(crate) skills: Vec<String>,
    check: String,
    pub(crate) constraints: String,
    visible_when: String,
}
// The base and extended slices share their prefix. Keep all origins
// available for reading saved projects, even after disabling the experiment.
pub(crate) fn catalogue(extended: bool) -> &'static [Need] {
    static DATA: OnceLock<(Vec<Need>, usize)> = OnceLock::new();
    fn read(file: &str) -> impl Iterator<Item = Need> + '_ {
        file.lines()
            .filter(|s| !s.trim().is_empty())
            .map(|s| serde_json::from_str(s).expect("validated initiative catalogue"))
    }
    let (all, base) = DATA.get_or_init(|| {
        let mut all = read(include_str!("../../data/initiative-needs/needs.jsonl")).collect::<Vec<_>>();
        let base = all.len();
        all.extend(read(include_str!("../../data/initiative-needs-atlas/needs.jsonl")));
        (all, base)
    });
    if extended { all } else { &all[..*base] }
}
fn needs() -> &'static [Need] {
    catalogue(true)
}

// Only the city and year are hard gates. The prose describes a scenario,
// not evidence that a particular resident has witnessed an event.
pub(crate) fn local_in(v: &ResidentView, extended: bool) -> impl Iterator<Item = &'static Need> + '_ {
    let year = SimTime::parse(&v.date)
        .filter(|t| !extended || t.date_string() == v.date)
        .map(|t| t.ymd().0)
        .unwrap_or(i32::MIN);
    catalogue(extended).iter().filter(move |n| {
        n.city == v.city
            && n.available_year <= year
            && !v.initiatives.iter().any(|c| c.need == n.problem)
    })
}
fn local(v: &ResidentView) -> impl Iterator<Item = &'static Need> + '_ {
    local_in(v, crate::initiatives::workshop::enabled())
}
fn select(v: &ResidentView, rng: &mut Rng) -> Option<&'static Need> {
    select_from(v, rng, local(v).collect())
}
fn select_from(v: &ResidentView, rng: &mut Rng, pool: Vec<&'static Need>) -> Option<&'static Need> {
    if pool.is_empty() {
        return None;
    }
    let field = v.occupation.as_ref().map_or_else(|| crate::life::profession_field(v.job.as_deref().unwrap_or("")), |job| job.field.as_str());
    let weights: Vec<_> = pool
        .iter()
        .map(|n| {
            if n.game.skills.iter().any(|s| s == field) {
                4.0
            } else {
                1.0
            }
        })
        .collect();
    Some(pool[rng.weighted(&weights)])
}
pub(crate) fn hint(v: &ResidentView) -> Option<String> {
    let at = SimTime::parse(&v.date)?;
    let n = select(v, &mut Rng::keyed(v.id.into(), &[at.0 as u64]))?;
    Some(format!(
        "Optional local hypothesis [{}], only if relevant. {} {} {} {}\n",
        n.id, n.game.visible_when, n.problem, n.game.constraints, n.game.check
    ))
}
pub(crate) fn local_idea(v: &ResidentView, rng: &mut Rng, track: Track, extended: bool) -> Option<Action> {
    let n = select_from(v, rng, local_in(v, extended).collect())?;
    let (name, step) = match track {
        Track::Venture => ("Пробная услуга", "Проверить спрос на платную помощь."),
        Track::Research => ("Сравнение", "Сравнить два варианта решения."),
        Track::Art => ("Выставка", "Показать пути участников на выставке."),
        Track::Civic => ("Соседский проект", "Собрать предложения жителей."),
    };
    let mut method = format!("{step} {} {}", n.game.check, n.game.constraints);
    if method.chars().count() > 240 {
        method = format!("{} {}", n.game.check, n.game.constraints);
    }
    let field = rng.pick(&n.game.skills).clone();
    let invite = v
        .people
        .iter()
        .filter(|p| p.id != v.id && p.age >= 18 && p.closeness >= 0.15)
        .max_by_key(|p| (p.closeness * 100.) as i32)
        .filter(|_| rng.chance(0.2 + 0.5 * v.traits.extraversion as f64))
        .map(|p| p.id);
    Some(Action::Propose {
        title: format!("{name} · {} · {}", n.topic, n.audience)
            .chars()
            .take(64)
            .collect(),
        need: n.problem.clone(),
        method,
        track,
        field,
        parent: None,
        invite,
    })
}

pub(crate) fn domain(field: &str) -> Option<Domain> {
    match field {
        "transport" | "driving" | "navigation" | "logistics" => Some(Domain::Transit),
        "music" | "singing" => Some(Domain::Acoustics),
        "engineering" | "electronics" => Some(Domain::Energy),
        "teaching" | "learning" | "mentoring" => Some(Domain::Education),
        _ => None,
    }
}

// Only use public findings and the resident's own work to choose candidates.
// The judge repeats validation and is the only place that charges for them.
fn scientific_action(w: &World, id: ResidentId, t: SimTime) -> Option<Science> {
    let valid = |a: &Science| w.discovery.validate_at(w, t, id, 120, a).is_ok();
    let view = w.discovery.view(id, t);
    for item in w
        .initiatives
        .personal(id)
        .filter(|i| {
            i.card.owner == id
                && i.card.track == Track::Research
                && i.card.stage == Stage::Published
                && i.card.updated <= t
                && !view.findings.contains_key(&i.card.id)
        })
        .take(6)
    {
        let Some(domain) = domain(&item.card.field) else {
            continue;
        };
        let a = Science::Register {
            id: item.card.id,
            domain,
            sources: vec![],
            opposes: None,
        };
        if valid(&a) {
            return Some(a);
        }
    }
    for f in view
        .findings
        .values()
        .rev()
        .filter(|f| {
            f.withdrawn.is_none()
                && f.my_review.is_none()
                && f.paper.owner != id
                && f.paper.partner != Some(id)
        })
        .take(12)
    {
        let method = if (id ^ f.paper.id) & 1 == 0 {
            Method::Replicate
        } else {
            Method::Critique
        };
        let a = Science::Review {
            id: f.paper.id,
            method,
        };
        if valid(&a) {
            return Some(a);
        }
    }
    None
}

pub(crate) fn offline(w: &World, v: &ResidentView, now: SimTime, r: &mut ReflectResponse) {
    if v.age < 18 {
        return;
    }
    if let [group] = r.actions.as_mut_slice()
        && let [p] = group.as_mut_slice()
        && let Primitive::Initiative {
            action: Action::Work { id, .. },
        } = p
        && let Some(plan) = w.initiative_plans.get(id)
        && let Some(step) = plan.work(v, now)
    {
        *p = step;
    }
    // A real adoption creates one opportunity on the following weekly turn.
    // Follow is its own optional, judged intent; it never awards followers directly.
    if r.intents.len() < 3
        && v.following < 12
        && let Some(c) = v
            .initiatives
            .iter()
            .find(|c| c.stage == Stage::Published && v.sources.contains(&c.id))
        && w.initiatives.recent_use(v.id, c.id, now)
        && c.owner != v.id
        && w.residents.get(&c.owner).is_some_and(|p| p.alive)
        && w.residents
            .get(&v.id)
            .is_some_and(|p| !p.following.contains(&c.owner))
        && Rng::keyed(w.seed, &[0x51de, v.id.into(), c.id.into()])
            .chance(0.3 + 0.55 * v.traits.openness as f64)
    {
        r.actions.resize_with(r.intents.len(), Vec::new);
        r.intents.push(format!(
            "Хочу следить за новыми работами автора «{}».",
            c.title
        ));
        r.actions.push(vec![Primitive::Follow { who: c.owner }]);
    }
    if r.intents.len() >= 3
        || r.actions
            .iter()
            .flatten()
            .any(|p| matches!(p, Primitive::Initiative { .. }))
        || w.initiatives.items.is_empty()
        || v.energy < 35.
        || v.cash_uah < 300.
    {
        return;
    }
    let mut rng = Rng::keyed(w.seed, &[0xd15c, v.id.into(), now.0 as u64]);
    if rng.chance(0.15 + 0.35 * v.traits.openness as f64)
        && let Some(action) = scientific_action(w, v.id, now)
    {
        let note = match action {
            Science::Register { id, .. } => {
                format!("Предложу исследование №{id} для независимой проверки.")
            }
            Science::Review { id, .. } => format!("Проверю выводы исследования №{id}."),
            _ => return,
        };
        r.intents.insert(0, note);
        r.actions.insert(0, vec![Primitive::Discovery { action }]);
    }
}

#[derive(Deserialize)]
struct Rates {
    track: [f64; 4],
}
#[derive(Deserialize)]
struct Weights {
    published: Rates,
    adopted: Rates,
}
fn rates(track: Track) -> Value {
    static MODEL: OnceLock<Weights> = OnceLock::new();
    let w = MODEL.get_or_init(|| {
        serde_json::from_str(include_str!("../../lab/initiatives/weights.json"))
            .expect("validated rates")
    });
    let index = match track {
        Track::Venture => 0,
        Track::Research => 1,
        Track::Civic => 2,
        Track::Art => 3,
    };
    let (p, a) = (w.published.track[index], w.adopted.track[index]);
    let (p, a) = if p < a {
        let m = (p + a) / 2.;
        (m, m)
    } else {
        (p, a)
    };
    json!({"published":p,"adopted":a})
}

pub(crate) fn details(w: &World, id: ResidentId, t: SimTime) -> Value {
    let visible = w.discovery.view(id, t);
    let mut out = serde_json::Map::new();
    for item in w
        .initiatives
        .personal(id)
        .filter(|i| i.card.updated <= t)
        .take(24)
    {
        let c = &item.card;
        let progress = w
            .initiative_plans
            .get(&c.id)
            .filter(|_| c.owner == id || c.partner == Some(id))
            .map(|plan| {
                let done = plan
                    .steps()
                    .iter()
                    .filter(|s| plan.completed(s.spec.id))
                    .count();
                json!({"done":done,"total":plan.steps().len()})
            });
        let origin = needs()
            .iter()
            .find(|n| n.problem == c.need && n.available_year <= c.created.ymd().0)
            .map(|n| {
                json!({"city":n.city, "id":n.id, "source":n.source_id,
                "year":n.available_year, "check":n.game.check, "audience":n.audience})
            });
        out.insert(
            c.id.to_string(),
            json!({
                "progress":progress, "origin":origin, "baseline":rates(c.track),
                "finding":visible.findings.get(&c.id)
            }),
        );
    }
    Value::Object(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mind::sample_view;

    #[test]
    fn city_and_year_are_hard_gates() {
        let mut v = sample_view();
        v.city = "kyiv".into();
        v.date = "2016-12-31".into();
        assert!(hint(&v).is_none());
        v.date = "2017-01-01".into();
        assert_eq!(local(&v).count(), 5);
        v.city = "unknown".into();
        assert!(hint(&v).is_none());
        v.date = "2021-01-01".into();
        for n in needs() {
            v.city = n.city.clone();
            assert_eq!(local_in(&v, true).any(|x| x.id == n.id), n.available_year <= 2021);
            if catalogue(false).iter().any(|x| x.id == n.id) {
                assert!(local(&v).any(|x| x.id == n.id));
            }
            assert!(n.problem.chars().count() <= 180);
            assert!(n.game.check.chars().count() + n.game.constraints.chars().count() < 240);
        }
        v.date = "bad".into();
        assert!(hint(&v).is_none());
    }
    #[test]
    fn frozen_rates_follow_export_order_and_logical_constraint() {
        for track in [Track::Venture, Track::Research, Track::Civic, Track::Art] {
            let b = rates(track);
            let p = b["published"].as_f64().unwrap();
            let a = b["adopted"].as_f64().unwrap();
            assert!(a >= 0. && a <= p && p <= 1.);
        }
        assert_eq!(rates(Track::Research)["published"], json!(0.54630872));
    }
}
