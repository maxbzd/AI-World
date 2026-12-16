//! Local owner entry point; the simulation engine also accepts a trusted
//! world id from a future Desktop host. This is not an HTTP endpoint.
use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
};
use anyhow::{Result, ensure};
use clap::Args;
use std::path::PathBuf;

#[derive(Args)]
pub struct MusicArgs {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Вымышленный сервис: spotify, apple_music, soundcloud
    #[arg(long, default_value = "spotify")]
    service: String,
    /// Перейти к каталогу исполнителя по его ID
    #[arg(long)]
    artist: Option<ResidentId>,
    #[arg(long, default_value_t = 0)]
    page: usize,
    /// Режим Бога. Выбрать жителя для просмотра/вмешательства
    #[arg(long)]
    player: Option<ResidentId>,
    /// Явное вмешательство: JSON Request. Полное прослушивание стоит 5 копеек
    #[arg(long, requires = "player")]
    apply: Option<String>,
}

pub fn run(args: MusicArgs) -> Result<()> {
    ensure!(
        std::env::var("AIWORLD_MUSIC").as_deref() == Ok("1"),
        "Эксперимент выключен. Для отдельной копии установите AIWORLD_MUSIC=1"
    );
    let mut sim = Sim::open_saved(
        &args.db,
        Pack::load(&args.pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    // Distinct files of the same seed (including forks) must not accept
    // one another's outstanding commands. No path is stored in the journal.
    let path = args.db.canonicalize()?;
    let tag = fnv1a(path.as_os_str().as_encoded_bytes());
    let world_id = &format!("cli-{tag:016x}-{:016x}", sim.world.seed);
    let access = match args.player {
        Some(actor) => Access::Player { world_id, actor },
        None => Access::Observer(world_id),
    };
    if let Some(input) = args.apply {
        ensure!(input.len() <= 8192, "Слишком большой запрос");
        let out = sim.music_command(access, serde_json::from_str(&input)?)?;
        println!("{}", serde_json::to_string_pretty(&out)?);
        ensure!(out.accepted, "Вмешательство отклонено: {:?}", out.reason);
    } else {
        let service: Service = serde_json::from_value(serde_json::Value::String(args.service))?;
        println!(
            "{}",
            serde_json::to_string_pretty(&sim.music_catalog(
                access,
                service,
                args.artist,
                args.page
            )?)?
        );
    }
    Ok(())
}
