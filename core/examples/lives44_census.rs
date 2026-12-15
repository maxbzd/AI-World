//! Copy this single probe unchanged onto the base commit for the A run.
use aiworld_core::{
    casting::CastBrief,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::WorkSchedule,
    pack::Pack,
    sim::Sim,
    studio::Founder,
};
use serde_json::json;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};
fn main() -> anyhow::Result<()> {
    let extra = std::env::args()
        .nth(1)
        .as_deref()
        .unwrap_or("0")
        .parse::<u64>()?;
    let pack_dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    for (first, count, size) in [(44101, 100, 24), (44301, 20, 120)] {
        for seed in first + extra..first + extra + count {
            let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
            let mut s = Sim::create_studio(
                Path::new(":memory:"),
                Pack::load(&pack_dir)?,
                seed,
                size,
                brain,
            )?;
            s.store.meta_set("studio", "pending")?;
            s.cast_batch(CastBrief::Realistic, None, true, |_, _, _| {})?;
            let mut counts = BTreeMap::<&str, usize>::new();
            let mut by_job = BTreeMap::<String, Vec<String>>::new();
            let mut titles = BTreeSet::new();
            let mut bios = BTreeSet::new();
            let mut goals = BTreeSet::new();
            let mut routines = BTreeSet::new();
            let mut roster = vec![];
            for r in s.world.residents.values() {
                let f = Founder::from_resident(r, s.world.now);
                f.validate(&s)?;
                let role = f.profession.as_deref().unwrap_or("-");
                let free = f
                    .occupation
                    .as_ref()
                    .is_some_and(|o| o.schedule == WorkSchedule::Freelance);
                let group = match role {
                    "entrepreneur" | "freelancer" => "independent",
                    "student" => "student",
                    "pensioner" => "pensioner",
                    "unemployed" | "-" => "unoccupied",
                    _ if free => "independent",
                    _ if f.wage > 0. => "employee",
                    _ => "unclassified",
                };
                *counts.entry(group).or_default() += 1;
                if matches!(
                    role,
                    "artist_designer"
                        | "journalist"
                        | "Фотомодель"
                        | "Подиумная модель"
                        | "Автор канала"
                        | "Стример"
                        | "Актёр"
                        | "Певец"
                        | "Музыкант"
                        | "Режиссёр сцены"
                        | "Техник театральной сцены"
                        | "Художник по свету"
                        | "Звукорежиссёр"
                        | "Мастер кукольных декораций"
                        | "Архивист городских звуков"
                        | "Редактор районного альманаха"
                        | "Разработчик музыкальных инструментов"
                ) {
                    *counts.entry("creative").or_default() += 1;
                }
                if role == "entrepreneur" {
                    *counts.entry("entrepreneur_label").or_default() += 1;
                }
                if f.occupation.is_some() {
                    *counts.entry("custom").or_default() += 1;
                }
                let p = &f.portrait;
                let goal = p.goals.short_term.first().cloned().unwrap_or_default();
                let routine = format!(
                    "{:?}:{}",
                    f.occupation.as_ref().map(|o| o.schedule),
                    p.daily_life.habits.join("|")
                );
                let cell = format!("{goal}/{routine}");
                by_job.entry(role.to_owned()).or_default().push(cell);
                titles.insert(role.to_owned());
                goals.insert(goal);
                routines.insert(routine);
                bios.insert(p.biography.replace(&f.name, "#"));
                roster.push(f);
            }
            let revision = format!("{:016x}", s.world.digest());
            s.start_cast(roster, &revision)?;
            let owners = s
                .world
                .businesses
                .values()
                .filter(|b| b.open)
                .map(|b| b.owner)
                .collect::<BTreeSet<_>>();
            let repeated = by_job.values().filter(|v| v.len() > 1);
            let varied = repeated
                .clone()
                .filter(|v| v.iter().any(|g| *g != v[0]))
                .count();
            println!(
                "{}",
                json!({"seed":seed,"n":size,"counts":counts,"owners":owners.len(),"distinct_jobs":titles.len(),"titles":titles,"repeated_jobs":repeated.count(),"varied_jobs":varied,"distinct_bios":bios.len(),"distinct_goals":goals.len(),"distinct_routines":routines.len()})
            );
        }
    }
    Ok(())
}
