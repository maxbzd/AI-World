//! A new controlled world or an observational read of an existing save. Never rewrites an input world.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    society::{
        Action,
        institutions::{Choice, Floor, Move, Target},
    },
};
use anyhow::{Context, Result, ensure};
use clap::{Parser, Subcommand};
use std::path::PathBuf;
#[derive(Parser)]
struct Cli {
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[command(subcommand)]
    command: Command,
}
#[derive(Subcommand)]
enum Command {
    /// Create a new synthetic case; all intentions pass through the native judge.
    Prepare {
        #[arg(long)]
        db: PathBuf,
        #[arg(long, default_value_t = 169)]
        seed: u64,
    },
    /// Render the same aggregate response used by the R6 resident dossier.
    Inspect {
        #[arg(long)]
        db: PathBuf,
        #[arg(long)]
        resident: u32,
    },
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn act(s: &mut Sim, id: u32, p: Primitive) -> Result<()> {
    // The public control deliberately mentions voting. Privacy must depend on the
    // actual primitive, never these phrases or a substring in an ordinary intent.
    let intent = match &p {
        Primitive::JoinGroup { .. } if id == 2 => "Открытый читательский совет о голосовании: PUBLIC-169",
        Primitive::Society { action: Action::Charter { change:Move::Cast { .. }, .. } } if id == 2 =>
            "Закрытая запись наблюдательного сценария: PRIVATE-169-CAST",
        _ => "Контрольное заседание клуба",
    };
    let a = s
        .act_now(id, intent, vec![p], s.world.now)?
        .remove(0);
    ensure!(a.ok, "отказ: {}", a.note);
    Ok(())
}
fn main() -> Result<()> {
    let cli = Cli::parse();
    let pack = Pack::load(&cli.pack)?;
    match cli.command {
        Command::Prepare { db, seed } => {
            ensure!(
                aiworld_core::society::institutions::enabled(),
                "Для контрольного нового мира задайте AIWORLD_INSTITUTIONS=open"
            );
            let mut s = Sim::create(&db, pack, seed, 12, brain())?;
            s.god(
                (1..=4).collect(),
                vec![GodOp::SetAge { years: 30 }],
                "Контрольный игровой состав",
            )?;
            act(
                &mut s,
                1,
                Primitive::CreateGroup {
                    name: "Городская читальня".into(),
                    topic: "книги".into(),
                },
            )?;
            let g = s.world.last_group;
            for id in 2..=4 {
                act(&mut s, id, Primitive::JoinGroup { group: g })?;
            }
            let charter = |s: &mut Sim, id, change| {
                let v = s
                    .world
                    .society
                    .institutions
                    .view(&s.world.residents, &s.world.groups[&g], id, s.world.now)
                    .context("нет прав")?;
                act(
                    s,
                    id,
                    Primitive::Society {
                        action: Action::Charter {
                            group: g,
                            serial: v.serial,
                            change,
                        },
                    },
                )
            };
            charter(
                &mut s,
                2,
                Move::Propose {
                    target: Target::Set(Floor::Chair),
                    reason: "Проверить право постановки обычных вопросов на голосование".into(),
                    quorum: 50,
                    days: 1,
                },
            )?;
            let p = s
                .world
                .society
                .institutions
                .view(&s.world.residents, &s.world.groups[&g], 2, s.world.now)
                .unwrap()
                .proposal
                .unwrap();
            charter(
                &mut s,
                3,
                Move::Discuss {
                    proposal: p,
                    text: "Один день достаточно для контрольного заседания".into(),
                },
            )?;
            charter(&mut s, 2, Move::Open { proposal: p })?;
            for (id, choice) in [
                (1, Choice::No),
                (2, Choice::Yes),
                (3, Choice::Yes),
                (4, Choice::Abstain),
            ] {
                charter(
                    &mut s,
                    id,
                    Move::Cast {
                        proposal: p,
                        choice,
                    },
                )?
            }
            charter(&mut s, 1, Move::Transfer { to: 2 })?;
            println!(
                "Новая игровая копия: {}. Голоса учтены, права ещё не изменились. Продвиньте мир обычной командой run --days 2.",
                db.display()
            );
        }
        Command::Inspect { db, resident } => {
            let s = Sim::open_saved(&db, pack, brain())?;
            let ev = s.store.events_of(resident, true, 120)?;
            let d = aiworld_core::dossier::dossier(&s.world, &s.pack, resident, &ev)
                .context("нет жителя")?;
            println!("{}", serde_json::to_string(&d)?);
        }
    };
    Ok(())
}
