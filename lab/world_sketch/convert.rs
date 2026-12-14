//! Only Proposal crosses the model boundary. The host owns Draft, including
//! the identities, money, local edits, locks and any pre-existing scenario.
use aiworld_core::{
    model::{Body, Portrait, Sex, Tier, Traits},
    sim::Sim,
    studio::{Founder, Scenario},
};
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const MAX_BYTES: usize = 64 * 1024;
pub const NEW_CASH: u64 = 80_000;

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Proposal {
    schema: String,
    add: Vec<NewPerson>,
    edit: Vec<Edit>,
    links: Vec<Relation>,
    firms: Vec<Business>,
    assumptions: Vec<String>,
    questions: Vec<String>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct NewPerson {
    id: String,
    name: String,
    sex: Sex,
    age: u32,
    city: String,
    district: String,
    biography: String,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Edit {
    id: String,
    biography: String,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Relation {
    from: String,
    to: String,
    kind: Kind,
    story: String,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Kind {
    ChildOf,
    Friends,
    Colleagues,
    Rivals,
    Married,
    Partners,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Business {
    name: String,
    kind: String,
    owner: String,
}

fn line(s: &str, max: usize, field: &str) -> Result<()> {
    ensure!(
        !s.is_empty() && s.trim() == s && s.chars().count() <= max
            && !s.chars().any(|c| c.is_control()
                || matches!(c, '\u{200b}'..='\u{200f}' | '\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}' | '\u{feff}')),
        "{field}: нужна непустая строка до {max} знаков без внешних пробелов и управляющих символов"
    );
    Ok(())
}

impl Proposal {
    fn parse(bytes: &[u8]) -> Result<Self> {
        ensure!(bytes.len() <= MAX_BYTES, "Ответ больше 64 КиБ");
        // Decode the typed input first: a Value alone would lose duplicate keys.
        let p: Self = serde_json::from_slice(bytes).context("Формат ответа")?;
        // Serde can also decode a struct from a positional sequence. Reject
        // that alternate representation at every depth, not just the root.
        ensure!(
            serde_json::to_value(&p)? == serde_json::from_slice::<serde_json::Value>(bytes)?,
            "Нужны именованные поля JSON"
        );
        ensure!(p.schema == "world-sketch/1", "Неизвестная версия схемы");
        ensure!(
            p.add.len() <= 32
                && p.edit.len() <= 32
                && p.links.len() <= 128
                && p.firms.len() <= 32
                && p.assumptions.len() <= 16
                && p.questions.len() <= 16,
            "Слишком большой пакет"
        );
        for s in p.assumptions.iter().chain(&p.questions) {
            line(s, 400, "Комментарий")?;
        }
        ensure!(
            !p.add.is_empty()
                || !p.edit.is_empty()
                || !p.links.is_empty()
                || !p.firms.is_empty()
                || !p.questions.is_empty(),
            "Нет ни изменений, ни вопросов"
        );
        Ok(p)
    }
}

fn alias(s: &str) -> bool {
    let Some(id) = s.strip_prefix('@') else {
        return false;
    };
    id.len() <= 32
        && id.as_bytes().first().is_some_and(u8::is_ascii_lowercase)
        && id
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'-' | b'_'))
}

impl NewPerson {
    fn founder(self, sim: &Sim, id: u32) -> Result<Founder> {
        line(&self.name, 120, "Имя")?;
        line(&self.biography, 800, "Биография")?;
        ensure!(
            (18..=120).contains(&self.age),
            "Допустимы только взрослые от 18 до 120 лет"
        );
        ensure!(self.city == "kyiv", "В этом примере доступен только kyiv");
        let mut portrait = Portrait {
            biography: self.biography,
            ..Portrait::default()
        };
        portrait.appearance.height_cm = 170.;
        portrait.appearance.attractiveness = 50.;
        portrait.mind.intelligence = 50.;
        let p = Founder {
            id,
            name: self.name,
            sex: self.sex,
            age: self.age,
            city: self.city,
            district: self.district,
            profession: None,
            occupation: None,
            wage: 0.,
            cash: NEW_CASH as f64,
            owns_home: false,
            lifestyle: Tier::Standard,
            citizenship: "UA".into(),
            languages: BTreeMap::from([("uk".into(), 1.)]),
            skill: 50.,
            traits: Traits {
                openness: 0.5,
                conscientiousness: 0.5,
                extraversion: 0.5,
                agreeableness: 0.5,
                neuroticism: 0.5,
            },
            body: Body {
                health: 95.,
                mood: 60.,
                energy: 80.,
                appearance: 50.,
                fitness: 50.,
            },
            portrait,
            real: false,
        };
        p.validate(sim)
            .with_context(|| format!("{}: не принят профиль", self.id))?;
        Ok(p)
    }
}

// The core's Link and Firm are deserialize-only with private fields. Keep
// these DTOs in studio/start wire format; never reproduce Scenario::events.
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Edge {
    pub from: u32,
    pub to: u32,
    pub kind: String,
    pub story: String,
    pub scores: [u8; 6],
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Firm {
    pub owner: u32,
    pub name: String,
    pub kind: String,
    pub capital: u64,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize)]
pub struct Scene {
    pub links: Vec<Edge>,
    pub firms: Vec<Firm>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Draft {
    pub people: Vec<Founder>,
    pub scene: Scene,
    pub next: u32,
    pub locked_bios: BTreeSet<u32>,
}

impl Draft {
    pub fn from_sim(sim: &Sim) -> Self {
        let w = &sim.world;
        Self {
            people: w
                .residents
                .values()
                .map(|r| Founder::from_resident(r, w.now))
                .collect(),
            scene: Scene::default(),
            next: w.residents.keys().next_back().copied().unwrap_or(0) + 1,
            locked_bios: BTreeSet::new(),
        }
    }

    pub fn start(&self, sim: &mut Sim, revision: &str) -> Result<()> {
        let scenario: Scenario = serde_json::from_value(serde_json::to_value(&self.scene)?)?;
        sim.start_scenario(self.people.clone(), revision, scenario)
    }
}

pub struct Plan {
    pub draft: Draft,
    pub aliases: BTreeMap<u32, String>,
    pub assumptions: Vec<String>,
    pub questions: Vec<String>,
}

pub fn convert(sim: &Sim, origin: &Draft, bytes: &[u8]) -> Result<Plan> {
    let mut p = Proposal::parse(bytes)?;
    let mut out = origin.clone();
    let mut ids = BTreeMap::new();
    let mut aliases = BTreeMap::new();
    for person in &out.people {
        ensure!(
            !person.real && person.age >= 18,
            "Ожидался учебный состав взрослых"
        );
        ensure!(
            person.id < out.next && ids.insert(format!("#{}", person.id), person.id).is_none(),
            "Некорректная нумерация исходного состава"
        );
    }
    // Only IDs already in the captured cast are editable, never a freshly
    // allocated numeric ID, a name, an array index or a new alias.
    let mut edited = BTreeSet::new();
    for edit in p.edit {
        line(&edit.biography, 800, "Биография")?;
        let &id = ids
            .get(&edit.id)
            .context("Правка требует существующий ID #…")?;
        ensure!(edited.insert(id), "Повтор правки #{id}");
        ensure!(
            !origin.locked_bios.contains(&id),
            "Биография #{id} защищена"
        );
        let person = out
            .people
            .iter_mut()
            .find(|x| x.id == id)
            .context("Персонаж удалён")?;
        ensure!(
            person.portrait.biography != edit.biography,
            "Правка #{id} ничего не меняет"
        );
        person.portrait.biography = edit.biography;
    }
    p.add.sort_by(|a, b| a.id.cmp(&b.id));
    for new in p.add {
        ensure!(alias(&new.id), "Новому герою нужен временный ID @…");
        let id = out.next;
        ensure!(id < 10_000_000, "Закончились номера героев");
        ensure!(
            ids.insert(new.id.clone(), id).is_none(),
            "Повтор временного ID {}",
            new.id
        );
        aliases.insert(id, new.id.clone());
        out.people.push(new.founder(sim, id)?);
        out.next += 1;
    }

    let resolve = |s: &str| -> Result<u32> {
        if let Some(&id) = ids.get(s) {
            return Ok(id);
        }
        if s.starts_with(['@', '#']) {
            bail!("Неизвестный ID {s:?}: проверьте состав");
        }
        bail!("Неоднозначная ссылка {s:?}: нужен ID, не имя")
    };
    let mut pairs: BTreeSet<_> = out.scene.links.iter().map(|l| (l.from, l.to)).collect();
    for relation in p.links {
        line(&relation.story, 800, "История")?;
        let (a, b) = (resolve(&relation.from)?, resolve(&relation.to)?);
        let (kind, scores) = match relation.kind {
            Kind::Friends => ("Друзья", [75, 70, 65, 5, 65, 5]),
            Kind::Rivals => ("Соперники", [25, 30, 55, 35, 10, 25]),
            Kind::Colleagues => ("Коллеги", [60, 60, 65, 5, 35, 5]),
            Kind::Married => ("брак", [85, 85, 75, 5, 85, 5]),
            Kind::Partners => ("пара", [80, 70, 70, 5, 75, 5]),
            Kind::ChildOf => ("родитель", [75, 70, 65, 5, 75, 5]),
        };
        let mut push = |from, to| -> Result<()> {
            ensure!(
                pairs.insert((from, to)),
                "Связь #{from} → #{to} уже задана, замена запрещена"
            );
            out.scene.links.push(Edge {
                from,
                to,
                kind: kind.into(),
                story: relation.story.clone(),
                scores,
            });
            Ok(())
        };
        push(a, b)?;
        // Shared memories are directional. A parent edge is *only* child →
        // parent: emitting the reverse would make the child their own ancestor.
        if a != b && !matches!(relation.kind, Kind::ChildOf) {
            push(b, a)?
        }
    }
    let mut brands: BTreeSet<_> = out
        .scene
        .firms
        .iter()
        .map(|f| f.name.trim().to_lowercase())
        .collect();
    for firm in p.firms {
        let owner = resolve(&firm.owner)?;
        line(&firm.name, 64, "Название фирмы")?;
        ensure!(
            firm.name.len() <= 240 && brands.insert(firm.name.to_lowercase()),
            "Проверьте длину или повтор названия фирмы"
        );
        let arch = sim
            .pack
            .archetypes
            .iter()
            .find(|a| a.id == firm.kind)
            .context("Неизвестная сфера бизнеса")?;
        out.scene.firms.push(Firm {
            owner,
            name: firm.name,
            kind: arch.id.clone(),
            capital: arch.min_capital_uah.ceil().max(1.) as u64,
        });
    }
    Ok(Plan {
        draft: out,
        aliases,
        assumptions: p.assumptions,
        questions: p.questions,
    })
}
