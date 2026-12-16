//! Local owner console in the real core CLI. Never a network authorization API.
use aiworld_core::{communities::Request, pack::Pack, sim::Sim, time::SimTime};
use anyhow::{Result, ensure};
use clap::Args;
use std::{io::Read, path::PathBuf};

#[derive(Args)]
pub(crate) struct Console {
    /// Только отдельная копия игрового мира. События №118 требуют совместимого клиента.
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// Включить эксперимент для копии; создание БД не включает его.
    #[arg(long,conflicts_with_all=["disable","god","send","step_to"])]
    enable: bool,
    /// Снять будущие брони, отменить очередь и отключить модуль, не стирая историю.
    #[arg(long,conflicts_with_all=["god","send","step_to"])]
    disable: bool,
    /// Режим Бога: открыть допустимый вид указанного вымышленного жителя.
    #[arg(long, conflicts_with = "step_to")]
    god: Option<u32>,
    /// Вмешаться от имени жителя: принять одну команду JSON из stdin.
    #[arg(long, requires = "god")]
    send: bool,
    /// Продвинуть настоящий мир до этой минуты R6 (MockMind; не более 30 суток).
    #[arg(long)]
    step_to: Option<i64>,
}
impl Console {
    pub(crate) fn run(self) -> Result<()> {
        let mut sim = Sim::open_saved(&self.db, Pack::load(&self.pack)?, super::brain())?;
        if self.enable || self.disable {
            sim.enable_communities(self.enable)?;
        }
        if let Some(until) = self.step_to {
            let t = SimTime(until);
            ensure!(sim.community_board(None)?.is_some(), "Эксперимент отключён");
            ensure!(
                t > sim.world.now
                    && t <= sim.world.now.plus_days(30)
                    && t <= SimTime::from_ymd(9999, 12, 31),
                "Неверная минута"
            );
            sim.run_until(t)?;
        }
        if self.send {
            let actor = self.god.expect("--send requires --god");
            eprintln!("AI World · режим Бога: вмешательство за жителя №{actor} в симуляции");
            let mut data = Vec::new();
            std::io::stdin()
                .lock()
                .take(16_385)
                .read_to_end(&mut data)?;
            ensure!(data.len() <= 16_384, "Команда слишком велика");
            let request: Request = serde_json::from_slice(&data)?;
            let reply = sim.community_change(actor, request)?;
            println!("{}", serde_json::to_string(&reply)?);
            ensure!(reply.accepted, "Изменение отклонено: {}", reply.reason);
        } else {
            if self.god.is_some() {
                eprintln!("AI World · режим Бога: просмотр, без действий жителя");
            }
            let view = sim.community_board(self.god)?;
            println!("{}", serde_json::to_string(&view)?);
            ensure!(self.god.is_none() || view.is_some(), "Нет доступа");
        }
        Ok(())
    }
}
