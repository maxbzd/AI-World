//! Выгрузка принятых предложений: только новые миры в памяти и MockMind.
use aiworld_core::{
    events::Event,
    initiatives::{Action, Card, Record, Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, ResidentId},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    time::{MIN_PER_WEEK, SimTime},
    world::World,
};
use anyhow::{Context, Result, bail, ensure};
use clap::Parser;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path};

const CATALOG: &str = include_str!("../../data/initiative-needs/needs.jsonl");

#[derive(Parser)]
struct Args {
    #[arg(long, default_value_t = 17101)]
    seed: u64,
    #[arg(long, default_value_t = 12, value_parser = clap::value_parser!(u32).range(..=1000))]
    worlds: u32,
    /// Размеры чередуются между мирами, каждый seed встречается один раз.
    #[arg(long, default_value = "12,24,48", value_delimiter = ',', value_parser = clap::value_parser!(u32).range(1..=256))]
    people: Vec<u32>,
    #[arg(long, default_value_t = 52, value_parser = clap::value_parser!(u32).range(..=260))]
    weeks: u32,
}

#[derive(Deserialize)]
struct Need {
    id: String,
    source_id: String,
    city: String,
    available_year: i32,
    signal: String,
    problem: String,
    audience: String,
    game: Check,
}

#[derive(Deserialize)]
struct Check {
    check: String,
    constraints: String,
}

// Карточка не хранит ID каталога. Совпадение должно объяснить всю
// формулировку, а не только заголовок или конец произвольного метода.
fn origins<'a>(needs: &'a [Need], city: &str, card: &Card) -> Vec<&'a Need> {
    let intro = match card.track {
        Track::Venture => "Проверить спрос на платную помощь.",
        Track::Research => "Сравнить два варианта решения.",
        Track::Art => "Показать пути участников на выставке.",
        Track::Civic => "Собрать предложения жителей.",
    };
    needs
        .iter()
        .filter(|n| {
            n.city == city
                && n.available_year <= card.created.ymd().0
                && n.problem == card.need
                && {
                    let method = format!("{} {}", n.game.check, n.game.constraints);
                    card.method == method || card.method == format!("{intro} {method}")
                }
        })
        .collect()
}

struct Trail {
    city: String,
    proposal: Card,
    published: Option<SimTime>,
    users: BTreeMap<ResidentId, SimTime>,
}

impl Trail {
    fn publish(&mut self, at: SimTime, who: ResidentId, card: &Card) -> Result<()> {
        ensure!(self.published.is_none() && self.proposal.created <= at);
        ensure!(card.stage == Stage::Published && card.updated == at);
        ensure!(card.owner == who && who == self.proposal.owner);
        self.published = Some(at);
        Ok(())
    }

    fn adopt(&mut self, at: SimTime, who: ResidentId, card: &Card) -> Result<()> {
        ensure!(self.published.is_some_and(|p| p <= at) && card.stage == Stage::Published);
        ensure!(card.owner != who && card.partner != Some(who));
        ensure!(!self.users.contains_key(&who), "Повторное применение");
        self.users.insert(who, at);
        Ok(())
    }
}

fn record(
    trails: &mut BTreeMap<u32, Trail>,
    replay: &World,
    at: SimTime,
    who: ResidentId,
    action: &Action,
    record: &Record,
) -> Result<()> {
    match (action, record) {
        (Action::Propose { .. }, Record::Save { card, step: None }) => {
            ensure!(card.owner == who && card.stage == Stage::Draft && card.created == at);
            if let Some(id) = card.parent {
                let source = trails
                    .get(&id)
                    .context("Нет опубликованного предшественника")?;
                let current = &replay
                    .initiatives
                    .items
                    .get(&id)
                    .context("Нет карточки источника")?
                    .card;
                let used = source.users.get(&who).is_some_and(|first| *first <= at);
                ensure!(
                    source.published.is_some_and(|time| time <= at)
                        && (used || current.owner == who || current.partner == Some(who))
                );
            }
            let city = replay
                .residents
                .get(&who)
                .context("Нет автора предложения")?
                .city
                .clone();
            ensure!(!trails.contains_key(&card.id), "Повторный ID проекта");
            trails.insert(
                card.id,
                Trail {
                    city,
                    proposal: card.clone(),
                    published: None,
                    users: BTreeMap::new(),
                },
            );
        }
        (Action::Publish { id, .. }, Record::Save { card, step: None }) if *id == card.id => {
            trails
                .get_mut(id)
                .context("Публикация без предложения")?
                .publish(at, who, card)?;
        }
        (Action::Adopt { id }, Record::Use { id: used }) if id == used => {
            let card = &replay
                .initiatives
                .items
                .get(id)
                .context("Применение без карточки")?
                .card;
            trails
                .get_mut(id)
                .context("Применение без предложения")?
                .adopt(at, who, card)?;
        }
        (
            Action::Reply { id, .. } | Action::Work { id, .. } | Action::Stop { id },
            Record::Save { card, .. },
        ) if *id == card.id && card.stage != Stage::Published => {
            ensure!(trails.contains_key(id), "Изменение без предложения");
        }
        _ => bail!("Действие с инициативой не соответствует записи"),
    }
    Ok(())
}

fn run(seed: u64, people: u32, weeks: u32, needs: &[Need]) -> Result<Value> {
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

    // Идём по журналу в порядке применения, не по дате последнего изменения.
    // Иначе переезд автора перепишет происхождение, а ответ на приглашение
    // (тоже Save в стадии Draft) можно принять за новое предложение.
    let mut replay = World::default();
    let mut trails = BTreeMap::new();
    for (at, event) in sim.store.load_events()? {
        if let Event::ActionResolved { id, actions, .. } = &event {
            for a in actions.iter().filter(|a| a.ok) {
                let Primitive::Initiative { action } = &a.primitive else {
                    continue;
                };
                let mut records = a.effects.iter().filter_map(|(who, delta)| match delta {
                    Delta::Initiative { record } => Some((who, record.as_ref())),
                    _ => None,
                });
                let (who, entry) = records.next().context("Принято действие без записи")?;
                ensure!(who == id && records.next().is_none());
                record(&mut trails, &replay, at, *who, action, entry)
                    .with_context(|| format!("seed={seed}, время={}", at.0))?;
            }
        }
        replay.apply(at, &event);
    }
    let digest = sim.world.digest();
    ensure!(
        replay.digest() == digest,
        "Ошибка воспроизведения seed={seed}"
    );
    let book = &sim.world.initiatives.items;
    ensure!(trails.len() == book.len());
    let mut rows = Vec::new();
    for idea in book.values() {
        let final_card = &idea.card;
        let trace = trails
            .get(&final_card.id)
            .context("Нет записи предложения")?;
        let c = &trace.proposal;
        let matches = origins(needs, &trace.city, c);
        let local = (matches.len() == 1).then(|| matches[0]);
        ensure!((final_card.stage == Stage::Published) == trace.published.is_some());
        ensure!(final_card.users as usize == trace.users.len());
        if let Some(parent) = c.parent {
            let src = trails.get(&parent).context("Неизвестный предшественник")?;
            ensure!(parent < c.id && src.published.is_some_and(|at| at <= c.created));
        }
        let mut row = json!({
            "id":c.id, "created":c.created, "owner":c.owner, "city":trace.city,
            "origin":match matches.len() {
                0 => "offline_other",
                1 => "catalog_match",
                _ => "catalog_ambiguous",
            },
            "observation":local.map(|n| json!({
                "id":n.id,"source_id":n.source_id,"signal":n.signal,"available_year":n.available_year
            })),
            "hypothesis":{
                "title":c.title,"need":c.need,"method":c.method,"track":c.track,
                "field":c.field,"parent":c.parent,"audience":local.map(|n| &n.audience),
                "check":local.map(|n| &n.game.check)
            },
            "outcome":{
                "stage":final_card.stage,"partner":final_card.partner,"published_at":trace.published,
                "first_used_at":trace.users.values().min(),"users":trace.users.len()
            }
        });
        if matches.len() > 1 {
            row["catalog_candidates"] = json!(matches.iter().map(|n| &n.id).collect::<Vec<_>>());
        }
        rows.push(row);
    }
    Ok(json!({
        "schema":"idea-audit/v1","seed":seed,"people":people,"weeks":weeks,"until":until,
        "pack":format!("{:016x}",sim.pack.hash), "initial":format!("{initial:016x}"),
        "catalog":format!("{:016x}",fnv1a(CATALOG.as_bytes())),
        "digest":format!("{digest:016x}"), "rows":rows
    }))
}

fn main() -> Result<()> {
    let args = Args::parse();
    ensure!(
        args.seed
            .checked_add(u64::from(args.worlds.saturating_sub(1)))
            .is_some(),
        "Переполнение seed"
    );
    let needs: Vec<Need> = CATALOG
        .lines()
        .filter(|s| !s.trim().is_empty())
        .map(serde_json::from_str)
        .collect::<Result<_, _>>()?;
    for offset in 0..args.worlds {
        let people = args.people[offset as usize % args.people.len()];
        println!(
            "{}",
            run(args.seed + u64::from(offset), people, args.weeks, &needs)?
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn card() -> Card {
        Card {
            id: 1,
            owner: 1,
            partner: None,
            invite: None,
            title: "Ярлык".into(),
            need: "Трудно заметить очередь за киоском".into(),
            method: "Сравнить два варианта решения. Измерить время. Не мешать проходу.".into(),
            field: "navigation".into(),
            track: Track::Research,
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

    fn need() -> Need {
        Need {
            id: "queue".into(),
            source_id: "source".into(),
            city: "kyiv".into(),
            available_year: card().created.ymd().0,
            signal: "Очередь".into(),
            problem: card().need,
            audience: "Пешеходы".into(),
            game: Check {
                check: "Измерить время.".into(),
                constraints: "Не мешать проходу.".into(),
            },
        }
    }

    #[test]
    fn provenance_requires_full_method_and_city() {
        let needs = [need()];
        let mut c = card();
        assert_eq!(origins(&needs, "kyiv", &c).len(), 1);
        assert!(origins(&needs, "london", &c).is_empty());
        c.method = "Другая работа. Измерить время. Не мешать проходу.".into();
        assert!(origins(&needs, "kyiv", &c).is_empty());
        c.method = "Измерить время. Не мешать проходу.".into();
        assert_eq!(origins(&[need(), need()], "kyiv", &c).len(), 2);
        let mut later = need();
        later.available_year += 1;
        assert!(origins(&[later], "kyiv", &c).is_empty());
    }

    #[test]
    fn unique_external_uses_follow_publication() {
        let mut c = card();
        let mut trace = Trail {
            city: "kyiv".into(),
            proposal: c.clone(),
            published: None,
            users: BTreeMap::new(),
        };
        assert!(trace.adopt(SimTime(9), 3, &c).is_err());
        c.stage = Stage::Published;
        c.partner = Some(2);
        c.updated = SimTime(20);
        assert!(trace.publish(SimTime(20), 2, &c).is_err());
        trace.publish(SimTime(20), 1, &c).unwrap();
        assert!(trace.publish(SimTime(20), 1, &c).is_err());
        for (time, who) in [(19, 3), (21, 1), (21, 2)] {
            assert!(trace.adopt(SimTime(time), who, &c).is_err());
        }
        trace.adopt(SimTime(21), 3, &c).unwrap();
        assert!(trace.adopt(SimTime(22), 3, &c).is_err());
        trace.adopt(SimTime(23), 4, &c).unwrap();
        assert_eq!(trace.users.len(), 2);
        assert_eq!(trace.users.values().min(), Some(&SimTime(21)));
    }
}
