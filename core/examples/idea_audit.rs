//! Выгрузка принятых предложений: только новые миры в памяти и MockMind.
use aiworld_core::{
    events::Event,
    initiatives::{Action, Card, Record, Stage},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    time::MIN_PER_WEEK,
    world::World,
};
use anyhow::{Result, ensure};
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

// Карточка не хранит ID каталога. Совпадения заголовка недостаточно; проверяем
// город автора на момент предложения, год, текст и обе части местного метода.
fn origin<'a>(needs: &'a [Need], city: &str, card: &Card) -> Option<&'a Need> {
    needs.iter().find(|n| {
        n.city == city
            && n.available_year <= card.created.ymd().0
            && n.problem == card.need
            && card
                .method
                .ends_with(&format!("{} {}", n.game.check, n.game.constraints))
    })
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
    let mut cities = BTreeMap::new();
    let mut first_use = BTreeMap::new();
    for (at, event) in sim.store.load_events()? {
        if let Event::ActionResolved { id, actions, .. } = &event {
            for a in actions.iter().filter(|a| a.ok) {
                let Primitive::Initiative { action } = &a.primitive else {
                    continue;
                };
                for (who, delta) in &a.effects {
                    let Delta::Initiative { record } = delta else {
                        continue;
                    };
                    ensure!(who == id);
                    match (action, record.as_ref()) {
                        (Action::Propose { .. }, Record::Save { card, step: None }) => {
                            ensure!(card.owner == *id && card.stage == Stage::Draft);
                            let city = replay.residents[id].city.clone();
                            ensure!(cities.insert(card.id, city).is_none());
                        }
                        (Action::Adopt { .. }, Record::Use { id }) => {
                            let card = &replay.initiatives.items[id].card;
                            ensure!(card.stage == Stage::Published && card.updated <= at);
                            ensure!(card.owner != *who && card.partner != Some(*who));
                            let first = first_use.entry(*id).or_insert(at);
                            *first = (*first).min(at);
                        }
                        _ => (),
                    }
                }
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
    ensure!(cities.len() == book.len());
    let mut rows = Vec::new();
    for idea in book.values() {
        let c = &idea.card;
        let city = &cities[&c.id];
        let local = origin(needs, city, c);
        let published = (c.stage == Stage::Published).then_some(c.updated);
        let used = first_use.get(&c.id);
        ensure!((c.users > 0) == used.is_some());
        if let Some(parent) = c.parent {
            let src = &book[&parent].card;
            ensure!(parent < c.id && src.stage == Stage::Published && src.updated <= c.created);
        }
        rows.push(json!({
            "id":c.id, "created":c.created, "owner":c.owner, "city":city,
            "origin":if local.is_some() {"catalog_match"} else {"offline_other"},
            "observation":local.map(|n| json!({
                "id":n.id,"source_id":n.source_id,"signal":n.signal,"available_year":n.available_year
            })),
            "hypothesis":{
                "title":c.title,"need":c.need,"method":c.method,"track":c.track,
                "field":c.field,"parent":c.parent,"audience":local.map(|n| &n.audience),
                "check":local.map(|n| &n.game.check)
            },
            "outcome":{
                "stage":c.stage,"partner":c.partner,"published_at":published,
                "first_used_at":used,"users":c.users
            }
        }));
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
