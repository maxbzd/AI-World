//! Fixed cohorts before intervention. Later births never become paired observations.
use super::{
    BTreeMap, BTreeSet, Event, Path, Result, Source, Stop, Value, World, checkpoint, ensure, json,
    reader, stamp,
};
use aiworld_core::{initiatives::Stage, projects::Status, world::Resident};
use serde::Serialize;

pub(super) struct Cohorts {
    pub hero: u32,
    contacts: BTreeSet<u32>,
    district: BTreeSet<u32>,
    alive: BTreeSet<u32>,
}

fn linked(me: &Resident, id: u32) -> bool {
    me.relations.contains_key(&id)
        || me.partner == Some(id)
        || me.children.contains(&id)
        || me.mother == Some(id)
        || me.father == Some(id)
}

impl Cohorts {
    pub fn new(w: &World, hero: u32) -> Self {
        let me = &w.residents[&hero];
        let alive: BTreeSet<_> = w.alive_ids().into_iter().collect();
        let contacts = alive
            .iter()
            .copied()
            .filter(|&id| id != hero && (linked(me, id) || linked(&w.residents[&id], hero)))
            .collect();
        let district = alive
            .iter()
            .copied()
            .filter(|id| {
                let r = &w.residents[id];
                r.city == me.city && r.district == me.district
            })
            .collect();
        Self {
            hero,
            contacts,
            district,
            alive,
        }
    }
    pub fn point(&self, w: &World, day: i64) -> Value {
        let me = &w.residents[&self.hero];
        let cash = |ids: &BTreeSet<u32>| {
            ids.iter()
                .filter_map(|id| {
                    let r = &w.residents[id];
                    r.alive.then_some(i128::from(r.cash_minor))
                })
                .sum::<i128>()
        };
        json!({"day":day, "date":w.now.to_string(), "hero":me.alive.then_some(me.cash_minor),
            "contacts":cash(&self.contacts), "district":cash(&self.district), "world":cash(&self.alive)})
    }
}

#[derive(PartialEq)]
pub(super) struct Outcome {
    pub hash: Value,
    pub points: Vec<Value>,
    people: BTreeMap<u32, Member>,
    projects: usize,
}
#[derive(PartialEq, Serialize)]
struct Member {
    id: u32,
    name: String,
    alive: bool,
    cash: Option<i64>,
    income: i128,
    relation: Option<f32>,
    contact: bool,
    city: String,
    district: String,
}

impl Outcome {
    pub fn read(
        db: &Path,
        w: &World,
        original: &Source,
        points: Vec<Value>,
        stop: &Stop,
        hero: u32,
        intervention: bool,
    ) -> Result<Self> {
        let db = reader(db)?;
        let mut q = db.prepare("SELECT seq,t,payload FROM events ORDER BY seq")?;
        let mut rows = q.query([])?;
        let mut earnings: BTreeMap<u32, i128> = BTreeMap::new();
        let mut add = |id, amount: i64| *earnings.entry(id).or_default() += i128::from(amount);
        let mut log = 0;
        let mut external = 0;
        let mut last = 0;
        let mut max_at = original.world.now.0;
        while let Some(row) = rows.next()? {
            checkpoint(stop)?;
            let (seq, at, raw): (i64, i64, String) = (row.get(0)?, row.get(1)?, row.get(2)?);
            ensure!(seq == last + 1, "Разрыв журнала копии");
            last = seq;
            log = stamp(seq, at, &raw, log);
            if seq == original.last {
                ensure!(
                    original.identity["log"] == format!("{log:016x}"),
                    "Изменилось начало журнала"
                );
            }
            if seq <= original.last {
                continue;
            }
            let event: Event = serde_json::from_str(&raw)?;
            max_at = max_at.max(at);
            ensure!(
                at >= original.world.now.0
                    && (at <= w.now.0 || matches!(event, Event::ActionResolved { .. })),
                "Событие вне окна"
            );
            match event {
                Event::Payday { id, amount_minor }
                | Event::CreatorIncome {
                    id, amount_minor, ..
                } => add(id, amount_minor),
                Event::BusinessMonthly { wages, .. } => {
                    for (id, n) in wages {
                        add(id, n)
                    }
                }
                Event::God { .. } => external += 1,
                _ => {}
            }
        }
        ensure!(
            last >= original.last && external == u32::from(intervention),
            "Неожиданное число вмешательств"
        );
        let hash = json!({"seq":last,"max_at":max_at,"log":format!("{log:016x}"),"state":format!("{:016x}",w.digest())});
        let me = &w.residents[&hero];
        let mut finished = BTreeSet::new();
        let people = w
            .residents
            .iter()
            .map(|(&id, r)| {
                finished.extend(
                    w.projects
                        .for_member(id)
                        .filter(|p| p.status == Status::Finished)
                        .map(|p| p.id),
                );
                (
                    id,
                    Member {
                        id,
                        name: r.name.clone(),
                        alive: r.alive,
                        cash: r.alive.then_some(r.cash_minor),
                        income: earnings.get(&id).copied().unwrap_or_default(),
                        relation: me.relations.get(&id).copied(),
                        contact: id != hero && (linked(me, id) || linked(r, hero)),
                        city: r.city.clone(),
                        district: r.district.clone(),
                    },
                )
            })
            .collect();
        let projects = finished.len()
            + w.initiatives
                .items
                .values()
                .filter(|i| i.card.stage == Stage::Published)
                .count();
        Ok(Self {
            hash,
            points,
            people,
            projects,
        })
    }
}

fn group(ids: &BTreeSet<u32>, result: &Outcome) -> Value {
    let members = || ids.iter().filter_map(|id| result.people.get(id));
    json!({"n":ids.len(),
        "income":members().map(|r|r.income).sum::<i128>(),
        "alive":members().filter(|r|r.alive).count(),
        "stable":members().filter(|r|r.cash.is_some_and(|cash|cash>=0)).count(),
        "cash":members().filter_map(|r|r.cash.map(i128::from)).sum::<i128>()})
}

pub(super) fn outcomes(w: &World, g: &Cohorts, a: &Outcome, b: &Outcome) -> Value {
    let mut gains = [0usize; 4];
    for id in &g.alive {
        let bucket = match (a.people[id].cash, b.people[id].cash) {
            (Some(x), Some(y)) if y > x => 0,
            (Some(x), Some(y)) if y < x => 1,
            (Some(_), Some(_)) => 2,
            _ => 3,
        };
        gains[bucket] += 1;
    }
    let hero = &w.residents[&g.hero];
    let pair = |ids| [group(ids, a), group(ids, b)];
    // Links in either result are shown too, but a post-fork ID is never
    // joined across branches, even if ID, name and date all look identical.
    let links: Vec<_> = g
        .alive
        .iter()
        .filter(|id| g.contacts.contains(id) || a.people[*id].contact || b.people[*id].contact)
        .map(|id| {
            json!({
                "before":g.contacts.contains(id),"a":a.people[id],"b":b.people[id]
            })
        })
        .collect();
    let new = |res: &Outcome| {
        res.people
            .values()
            .filter(|r| !w.residents.contains_key(&r.id))
            .map(|r| json!(r))
            .collect::<Vec<_>>()
    };
    json!({"hero":[a.people[&g.hero],b.people[&g.hero]], "links":links, "new":[new(a),new(b)],
        "city":hero.city,"area":hero.district, "contacts":pair(&g.contacts),
        "district":pair(&g.district),"world":pair(&g.alive),"projects":[a.projects,b.projects],
        "gains":gains})
}
