//! Experimental offline selection only. Never rewrite a model's free response:
//! ordinary Propose/Work and the world judge remain the sole execution path.
use super::{Action, Card, Motif, PROBLEMS, Stage, Track, life};
use crate::{
    initiative_runtime::{self, Need},
    mind::ResidentView,
    rng::{Rng, fnv1a},
    time::SimTime,
};
use std::{collections::BTreeMap, sync::OnceLock};

pub fn enabled() -> bool {
    std::env::var_os("AIWORLD_INVENTIONS").as_deref() == Some(std::ffi::OsStr::new("open"))
}

type Text = &'static str;

#[derive(Clone, Copy)]
struct Change {
    family: Text,
    field: Text,
    name: Text,
    step: Text,
    stop: Text,
}
struct Brief {
    audience: Text,
    sample: Text,
    limit: Text,
    local: Option<&'static Need>,
    changes: Vec<Change>,
}

fn family(m: Motif) -> Text {
    match m {
        Motif::Map => "Map",
        Motif::Pool => "Pool",
        Motif::Match => "Match",
        Motif::Relay => "Relay",
        Motif::Model => "Model",
        Motif::Signal => "Signal",
        Motif::Trial => "Trial",
        Motif::Archive => "Archive",
    }
}

// Keep a short label in the 64-character title. The full audience remains
// available with the original source in the dossier. Never cut a safeguard.
fn audience(n: &'static Need) -> Text {
    match n.id.as_str() {
        "kyiv.press-at-home" => "Читатели с трудностями чтения",
        "berlin.school-exit" => "Молодёжь без аттестата",
        "berlin.two-homes" => "Живущие отдельно родители",
        "warsaw.water-points" => "Жители восточных районов",
        "warsaw.clinic-distance" => "Сопровождающие в Рембертуве",
        "warsaw.museum-night" => "Музейщики и зрители",
        "warsaw.shared-bikes" => "Велосипедисты Белоленки",
        "new_york.transit-rent" => "Семьи в поиске жилья у метро",
        "new_york.workplace-reach" => "Работодатели у недоступных станций",
        "new_york.care-subsidy" => "Семьи с детьми до трёх лет",
        "london.language-participation" => "Начинающие говорить по-английски",
        _ => &n.audience,
    }
}

fn records<const N: usize>(data: Text) -> impl Iterator<Item = [Text; N]> {
    data.lines()
        .filter(|s| !s.is_empty() && !s.starts_with('#'))
        .map(|s| {
            s.split('|')
                .collect::<Vec<_>>()
                .try_into()
                .expect("checked workshop table")
        })
}

fn library() -> &'static BTreeMap<Text, Brief> {
    static BOOK: OnceLock<BTreeMap<Text, Brief>> = OnceLock::new();
    BOOK.get_or_init(|| {
        let mut book = BTreeMap::new();
        for [name, audience, limit, stop, sample] in records(include_str!("briefs.txt")) {
            let p = PROBLEMS
                .iter()
                .find(|p| p.name == name)
                .expect("known problem");
            let changes = p
                .approaches
                .iter()
                .enumerate()
                .map(|(i, &(motif, step))| Change {
                    family: family(motif),
                    field: p.skills[i % 2],
                    name: motif.label(),
                    step,
                    stop,
                })
                .collect();
            book.insert(
                p.need,
                Brief {
                    audience,
                    sample,
                    limit,
                    local: None,
                    changes,
                },
            );
        }
        let mut keys = BTreeMap::new();
        let samples: BTreeMap<_, _> = records(include_str!("samples.txt"))
            .map(|[id, count]| (id, count))
            .collect();
        for n in initiative_runtime::catalogue(true) {
            keys.insert(n.id.as_str(), n.problem.as_str());
            book.insert(
                n.problem.as_str(),
                Brief {
                    audience: audience(n),
                    sample: samples[n.id.as_str()],
                    limit: &n.game.constraints,
                    local: Some(n),
                    changes: vec![],
                },
            );
        }
        // Reuse the edited interventions, not the earlier unrefined drafts.
        let edits: BTreeMap<_, _> =
            records(include_str!("../../../lab/idea_diversity/refinements.txt"))
                .map(|[name, step, stop]| (name, (step, stop)))
                .collect();
        for data in [
            include_str!("../../../lab/idea_diversity/methods.txt"),
            include_str!("../../../lab/idea_diversity/local.txt"),
        ] {
            let mut key = "";
            for line in data
                .lines()
                .filter(|s| !s.is_empty() && !s.starts_with('#'))
            {
                if let Some(k) = line.strip_prefix('[').and_then(|s| s.strip_suffix(']')) {
                    key = keys.get(k).copied().unwrap_or(k);
                    continue;
                }
                let [family, field, name, step, stop] = records(line).next().unwrap();
                let (step, stop) = edits.get(name).copied().unwrap_or((step, stop));
                book.get_mut(key).unwrap().changes.push(Change {
                    family,
                    field,
                    name,
                    step,
                    stop,
                });
            }
        }
        for [id, family, field, name, step, stop] in records(include_str!("pilots.txt")) {
            book.get_mut(keys[id]).unwrap().changes.push(Change {
                family,
                field,
                name,
                step,
                stop,
            });
        }
        book
    })
}

fn trials(track: Track) -> [Text; 2] {
    match track {
        Track::Civic => ["До/после", "Повтор до/после"],
        Track::Research => ["С контролем", "Повтор с контролем"],
        Track::Venture => ["С услугой и без", "Повтор с услугой и без"],
        Track::Art => ["До/после показа", "Повтор до/после показа"],
    }
}

impl Brief {
    fn title(&self, m: Change) -> String {
        format!("{} · {}", m.name, self.audience)
    }
    fn method(&self, m: Change, trial: Text) -> String {
        format!(
            "{}. {}: {}. Стоп: {}. {}",
            m.step, trial, self.sample, m.stop, self.limit
        )
    }
}

// Attribution requires the whole intervention, test and stop criterion.
// A free response sharing an opening phrase is not evidence of a transfer.
fn recognized(c: &Card) -> Option<Change> {
    let b = library().get(c.need.as_str())?;
    if let Some(n) = b.local
        && n.available_year > c.created.ymd().0
    {
        return None;
    }
    b.changes.iter().copied().find(|m| {
        c.method.starts_with(m.step)
            && trials(c.track)
                .into_iter()
                .any(|t| b.method(*m, t) == c.method)
    })
}

// For a transfer to a *different* problem, require the same specific family.
// For a variant of the *same* problem require a different intervention.
fn builds_on(c: &Card, need: &str, m: Change) -> bool {
    if let Some(old) = recognized(c) {
        return if need == c.need {
            old.step != m.step
        } else {
            old.family == m.family
        };
    }
    super::origin(c).is_some_and(|old| {
        if need == c.need {
            family(old) != m.family
        } else {
            family(old) == m.family
        }
    })
}

fn known(v: &ResidentView, c: &Card) -> bool {
    c.stage == Stage::Published && (c.team(v.id) || v.sources.contains(&c.id))
}

/// Reconsider one procedural seed, either in actual play or against a frozen
/// pre-action state in the lab. No private path history or future outcomes.
pub fn candidate(v: &ResidentView, seed: &Action) -> Result<Action, Text> {
    let Action::Propose {
        need,
        method,
        field,
        track,
        parent,
        invite,
        ..
    } = seed
    else {
        return Err("не замысел");
    };
    let at = SimTime::parse(&v.date)
        .filter(|at| at.date_string() == v.date)
        .ok_or("дата")?;
    if v.age < 18 || !v.energy.is_finite() || v.energy < 13. || !v.skill.is_finite() {
        return Err("нет готовности");
    }
    // Offline work will stop below this reserve for all paid tracks.
    if !v.cash_uah.is_finite() || v.cash_uah < if *track == Track::Civic { 0. } else { 150. } {
        return Err("нет резерва");
    }
    let b = library().get(need.as_str()).ok_or("нет задачи")?;
    if let Some(n) = b.local
        && !initiative_runtime::local_in(v, true).any(|x| x.id == n.id)
    {
        return Err("местная гипотеза недоступна");
    }
    let visible = v
        .initiatives
        .iter()
        .filter(|c| c.created <= c.updated && c.updated <= at)
        .collect::<Vec<_>>();
    let role = v
        .occupation
        .as_ref()
        .map(|j| j.field.as_str())
        .or_else(|| v.job.as_deref().map(life::profession_field));
    // A voluntary stop after one successful step is not proof of failure.
    // Three passes reach Ready: a fourth attempt proves at least one miss.
    let failed = visible
        .iter()
        .any(|c| c.team(v.id) && c.stage == Stage::Stopped && c.need == *need && c.attempts > 3);
    let mut options = Vec::new();
    let mut weights = Vec::new();
    for &m in &b.changes {
        if b.local
            .is_some_and(|n| !n.game.skills.iter().any(|s| s == m.field))
        {
            continue;
        }
        let title = b.title(m);
        if visible.iter().any(|c| {
            (c.owner == v.id
                && crate::initiatives::norm(&c.title) == crate::initiatives::norm(&title))
                || (c.need == *need && c.method.split(". ").next() == Some(m.step))
        }) {
            continue;
        }
        let source = visible
            .iter()
            .find(|c| known(v, c) && builds_on(c, need, m) && parent.is_none_or(|id| id == c.id));
        if parent.is_some() && (source.is_none() || method.split(". ").next() != Some(m.step)) {
            continue;
        }
        let trial = trials(*track)[usize::from(failed)];
        let text = b.method(m, trial);
        if text.chars().count() > 240 || title.chars().count() > 64 {
            continue;
        }
        let skill = if parent.is_some() {
            field.as_str()
        } else {
            m.field
        };
        let studied = visible.iter().any(|c| known(v, c) && c.field == skill);
        let weight = 1.
            + if role == Some(skill) { 3. } else { 0. }
            + if studied { 2. } else { 0. }
            + if source.is_some() { 2. } else { 0. };
        weights.push(weight);
        options.push(Action::Propose {
            title,
            need: need.clone(),
            method: text,
            track: *track,
            field: skill.into(),
            parent: source.map(|c| c.id),
            invite: *invite,
        });
    }
    if options.is_empty() {
        return Err("нет нового допустимого способа");
    }
    let mut rng = Rng::keyed(
        v.id.into(),
        &[
            at.0 as u64,
            fnv1a(need.as_bytes()),
            fnv1a(method.as_bytes()),
        ],
    );
    // Try a deliberate transfer with the original openness-dependent
    // probability, but only among interventions with a verified source.
    let credited = |a: &Action| {
        matches!(
            a,
            Action::Propose {
                parent: Some(_),
                ..
            }
        )
    };
    if parent.is_none()
        && options.iter().any(credited)
        && rng.chance(0.35 + 0.3 * f64::from(v.traits.openness))
    {
        for (a, weight) in options.iter().zip(&mut weights) {
            if !credited(a) {
                *weight = 0.;
            }
        }
    }
    Ok(options.swap_remove(rng.weighted(&weights)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mind::sample_view;
    use std::collections::BTreeSet;

    fn adult() -> ResidentView {
        let mut v = sample_view();
        v.date = "2019-09-01".into();
        v.age = 31;
        v.cash_uah = 1000.;
        v.energy = 80.;
        v.job = None;
        v.occupation = None;
        v
    }
    fn seed(need: &str) -> Action {
        Action::Propose {
            need: need.into(),
            title: "Задача".into(),
            method: "Набросок".into(),
            track: Track::Research,
            invite: Some(9),
            field: "planning".into(),
            parent: None,
        }
    }
    fn card(v: &ResidentView, change: Change) -> Card {
        let at = SimTime::parse(&v.date).unwrap().plus_days(-1);
        let need = PROBLEMS[0].need;
        let b = &library()[need];
        Card {
            id: 7,
            owner: v.id + 1,
            partner: None,
            invite: None,
            title: b.title(change),
            need: need.into(),
            method: b.method(change, trials(Track::Research)[0]),
            field: change.field.into(),
            track: Track::Research,
            parent: None,
            stage: Stage::Published,
            created: at,
            updated: at,
            attempts: 3,
            fee_uah: 0,
            users: 0,
            owner_work: true,
            partner_work: false,
        }
    }

    #[test]
    fn every_method_fits_every_track_with_unabridged_safeguards() {
        assert_eq!(library().len(), 127);
        use crate::{
            mind::{Brain, CacheMode},
            mock::MockMind,
            pack::Pack,
            sim::Sim,
        };
        use std::path::Path;
        let pack =
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
                .unwrap();
        let sim = Sim::create(
            Path::new(":memory:"),
            pack,
            183000,
            24,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap();
        let w = &sim.world;
        let at = w.start;
        let (&who, r) = w
            .residents
            .iter()
            .find(|(_, r)| r.age(at) >= 18 && r.body.energy > 25.)
            .unwrap();
        let mut count = 0;
        for (&need, b) in library() {
            assert!(crate::initiatives::clean(need, 180));
            assert!(!b.audience.is_empty() && !b.limit.is_empty() && !b.changes.is_empty());
            let mut seen = BTreeSet::new();
            for &m in &b.changes {
                assert!(!m.step.contains(". ") && !m.stop.is_empty() && seen.insert(m.step));
                assert!(life::SUBJECTS.iter().any(|x| x.0 == m.field), "{}", m.field);
                if let Some(n) = b.local {
                    assert!(n.game.skills.iter().any(|s| s == m.field), "{}", n.id);
                }
                let title = b.title(m);
                assert!(crate::initiatives::clean(&title, 64), "{title}");
                for track in [Track::Venture, Track::Civic, Track::Research, Track::Art] {
                    for trial in trials(track) {
                        let method = b.method(m, trial);
                        assert!(
                            crate::initiatives::clean(&method, 240),
                            "{}: {method}",
                            method.chars().count()
                        );
                        assert!(
                            method.ends_with(b.limit)
                                && method.contains(m.stop)
                                && method.contains(b.sample)
                        );
                        // Pure judge calls: no writes, no changes to start-city shares.
                        let action = Action::Propose {
                            title: title.clone(),
                            method,
                            need: need.into(),
                            track,
                            field: m.field.into(),
                            parent: None,
                            invite: None,
                        };
                        let when = b
                            .local
                            .map_or(at, |n| at.max(SimTime::from_ymd(n.available_year, 1, 1)));
                        let result =
                            crate::initiatives::resolve(w, who, when, r.cash_minor, &action)
                                .unwrap();
                        assert!(result.ok && result.effects.len() == 2 && result.minutes == 30);
                        count += 1;
                    }
                }
            }
        }
        assert_eq!(count, (20 * 8 + 48 * 2 + 59) * 8);
    }

    #[test]
    fn one_hundred_seven_city_cases_at_boundary_including_unpopulated_city() {
        let all = initiative_runtime::catalogue(true);
        assert_eq!(initiative_runtime::catalogue(false).len(), 65);
        assert_eq!(all.len(), 107);
        let mut v = adult();
        let mut cities = BTreeSet::new();
        for (i, n) in all.iter().enumerate() {
            cities.insert(&n.city);
            v.city = n.city.clone();
            v.date = format!("{}-12-31", n.available_year - 1);
            let a = seed(&n.problem);
            assert!(candidate(&v, &a).is_err());
            v.date = format!("{}-01-01", n.available_year);
            assert_eq!(
                initiative_runtime::local_in(&v, false).any(|x| x.id == n.id),
                i < 65
            );
            let Action::Propose {
                field,
                method,
                invite,
                parent,
                ..
            } = candidate(&v, &a).unwrap()
            else {
                panic!()
            };
            assert!(n.game.skills.contains(&field));
            assert!(method.ends_with(&n.game.constraints));
            assert_eq!((invite, parent), (Some(9), None));
            v.city = "unknown".into();
            assert!(candidate(&v, &a).is_err());
        }
        assert_eq!(cities.len(), 9);
    }

    #[test]
    fn personal_skill_changes_choices_but_generic_skill_is_not_a_profession() {
        let mut v = adult();
        let count =
            |v: &ResidentView| {
                (0..256).filter(|i| {
            let mut a = seed(PROBLEMS[0].need);
            if let Action::Propose { method,.. } = &mut a { *method = format!("предложение {i}"); }
            matches!(candidate(v, &a),Ok(Action::Propose {field,..}) if field == "teaching")
        }).count()
            };
        let initial = count(&v);
        v.skill = 98.;
        assert_eq!(count(&v), initial);
        v.job = Some("teacher".into());
        assert!(count(&v) > initial);
    }

    #[test]
    fn attribution_requires_real_access_exact_method_and_no_future_knowledge() {
        let mut v = adult();
        let m = library()[PROBLEMS[0].need].changes[0];
        let c = card(&v, m);
        let a = seed(&c.need);
        v.initiatives.push(c.clone());
        let parent = |v: &ResidentView| match candidate(v, &a).unwrap() {
            Action::Propose {
                parent,
                invite: Some(9),
                ..
            } => parent,
            _ => panic!(),
        };
        assert_eq!(parent(&v), None);
        v.sources.push(c.id);
        assert_eq!(parent(&v), Some(c.id));
        v.initiatives[0].method.push_str(" Выдать премию.");
        assert_eq!(parent(&v), None);
        v.initiatives[0] = c;
        v.initiatives[0].updated = v.initiatives[0].updated.plus_days(3);
        assert_eq!(parent(&v), None);
    }

    #[test]
    fn a_budget_needs_a_time_window_not_a_single_customer_order() {
        let p = PROBLEMS
            .iter()
            .find(|p| p.name == "Неровный месяц")
            .unwrap();
        let mut a = seed(p.need);
        if let Action::Propose { track, .. } = &mut a {
            *track = Track::Venture;
        }
        let Action::Propose { method, .. } = candidate(&adult(), &a).unwrap() else {
            panic!()
        };
        assert!(method.contains("два месяца") && !method.contains("Один заказ"));
    }

    #[test]
    fn voluntary_stop_without_known_failure_is_not_a_failed_pilot() {
        let mut v = adult();
        let need = PROBLEMS[0].need;
        let mut c = card(&v, library()[need].changes[0]);
        c.owner = v.id;
        c.stage = Stage::Stopped;
        c.attempts = 1;
        v.initiatives.push(c);
        let Action::Propose { method, .. } = candidate(&v, &seed(need)).unwrap() else {
            panic!()
        };
        assert!(!method.contains("Повтор"));
    }

    #[test]
    fn retry_changes_mechanism_and_probe_but_never_drafts_a_success() {
        let mut v = adult();
        let need = PROBLEMS[0].need;
        let mut c = card(&v, library()[need].changes[0]);
        let old = c.method.clone();
        c.attempts = 4;
        c.stage = Stage::Stopped;
        c.owner = v.id;
        v.initiatives.push(c);
        let Action::Propose { method, parent, .. } = candidate(&v, &seed(need)).unwrap() else {
            panic!()
        };
        assert_ne!(method.split(". ").next(), old.split(". ").next());
        assert!(method.contains("Повтор") && parent.is_none());
    }

    #[test]
    fn exhausted_bad_or_unaffordable_inputs_abstain_without_truncation() {
        let mut v = adult();
        let need = PROBLEMS[0].need;
        let a = seed(need);
        assert!(candidate(&v, &Action::Stop { id: 1 }).is_err());
        assert!(candidate(&v, &seed("")).is_err());
        assert!(candidate(&v, &seed(&"П".repeat(150_000))).is_err());
        v.cash_uah = 149.;
        assert!(candidate(&v, &a).is_err());
        v.cash_uah = f64::NAN;
        assert!(candidate(&v, &a).is_err());
        v.cash_uah = 150.;
        v.date = "2019-02-31".into();
        assert!(candidate(&v, &a).is_err());
        v.date = "2019-02-28".into();
        assert!(candidate(&v, &a).is_ok());
        for &m in &library()[need].changes {
            v.initiatives.push(card(&v, m));
        }
        assert!(candidate(&v, &a).is_err());
    }
}
