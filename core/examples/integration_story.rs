//! Controlled continuation of scripts/integration/journey.py, never a game policy.
//! Requires a disposable fixture. The original remains closed and is not modified.
use aiworld_core::{
    casting::CastBrief,
    initiatives::{Action, Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, Sex},
    pack::Pack,
    sim::{PersonSpec, Sim},
};
use anyhow::{Context, Result, ensure};
use std::path::PathBuf;

fn act(sim: &mut Sim, action: Action) -> Result<()> {
    let actions = sim.act_now(
        6,
        "Сценарий №26",
        vec![Primitive::Initiative { action }],
        sim.world.now,
    )?;
    ensure!(
        actions.len() == 1 && actions[0].ok,
        "Шаг отклонён: {actions:?}"
    );
    Ok(())
}

fn main() -> Result<()> {
    let root = PathBuf::from(
        std::env::args_os()
            .nth(1)
            .context("Нужна временная папка №26")?,
    );
    ensure!(
        root.canonicalize()?
            .starts_with(std::env::temp_dir().canonicalize()?)
            && root.join("synthetic-26").is_file(),
        "Только временный профиль №26"
    );
    let mut sim = Sim::open_saved(
        &root.join("world.db"),
        Pack::load(&root.join("pack"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    ensure!(
        sim.world.seed == 26001
            && sim.world.now.0 == 0
            && sim.world.residents.len() == 6
            && sim.world.residents[&6].name == "Марта Власна"
            && sim.world.businesses[&1].owner == 6
            && sim.world.initiatives.items.is_empty(),
        "Ожидался только что подтверждённый синтетический состав"
    );
    for name in ["Слухач", "Леся"] {
        sim.add_person(PersonSpec {
            name: name.into(),
            age: 30,
            sex: Sex::Female,
            district: Some("obolonskyi".into()),
            profession: None,
            cash_uah: Some(5_000.),
            traits: None,
            about: String::new(),
            real: false,
            brief: CastBrief::Realistic,
        })?;
    }
    sim.god(
        vec![6],
        vec![
            GodOp::SetStat {
                stat: "energy".into(),
                value: 100.,
            },
            GodOp::SetStat {
                stat: "skill".into(),
                value: 90.,
            },
        ],
        "Подготовленный сценарий для проверки занятия",
    )?;
    act(
        &mut sim,
        Action::Propose {
            title: "Архив звуков после смены".into(),
            need: "Соседям с вечерним графиком трудно записывать голоса района".into(),
            method: "Оцифровать кассеты и сравнить разборчивость одной записи до и после очистки"
                .into(),
            field: "music".into(),
            track: Track::Art,
            parent: None,
            invite: None,
        },
    )?;
    // Advance only the fixture calendar. No claim of autonomous intent or demand.
    for attempt in 1..=9 {
        sim.world.now = sim.world.now.plus_days(1);
        sim.store.meta_set("now", &sim.world.now.0.to_string())?;
        act(
            &mut sim,
            Action::Work {
                id: 1,
                note: format!("Проверка на кассете №{attempt}"),
            },
        )?;
        let card = &sim.world.initiatives.items[&1].card;
        println!("Попытка {attempt}: {:?}", card.stage);
        if card.stage == Stage::Ready {
            sim.world.now = sim.world.now.plus_days(1);
            sim.store.meta_set("now", &sim.world.now.0.to_string())?;
            act(&mut sim, Action::Publish { id: 1, fee_uah: 0 })?;
            return Ok(());
        }
    }
    anyhow::bail!("Сценарий не дошёл до публикации")
}
