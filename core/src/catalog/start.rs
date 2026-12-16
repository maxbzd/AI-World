use super::*;
use crate::{mind::Brain, model::Primitive, pack::Pack};
use anyhow::{Context, bail};
use clap::Args;
use std::path::{Path, PathBuf};

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Settings {
    version: u32,
    mode: Mode,
}

pub(super) fn settings_mode(raw: Option<&str>) -> Result<Mode> {
    let Some(raw) = raw else {
        return Ok(Mode::Off);
    };
    let cfg: Settings = serde_json::from_str(raw).context("Повреждена настройка каталога")?;
    ensure!(cfg.version == 1, "Неизвестная версия каталога");
    Ok(cfg.mode)
}

/// Optional recipe for `aiworld new`. A creation-time intervention, never an
/// observer action or a background command replayed on open.
#[derive(Args, Debug, Default)]
pub struct Start {
    /// Условия мира: modern, calendar, empty. Без параметра каталог отключён.
    #[arg(long, value_enum, default_value="off", num_args=0..=1, default_missing_value="modern")]
    pub catalog: Mode,
    /// Явное вмешательство при создании: номер жителя, который начнёт приложение.
    #[arg(long, requires = "first_app")]
    pub founder: Option<u32>,
    /// Имя работы (не запущенного сервиса). Время по решению судьи R6.
    #[arg(long, requires = "founder")]
    pub first_app: Option<String>,
}

impl Start {
    pub fn create(
        self,
        db: &Path,
        pack: Pack,
        seed: u64,
        residents: u32,
        brain: Brain,
    ) -> Result<Sim> {
        let app = match (self.founder, self.first_app) {
            (None, None) => None,
            (Some(id), Some(title))
                if self.catalog != Mode::Off
                    && (1..=residents).contains(&id)
                    && title.trim() == title
                    && (1..=60).contains(&title.chars().count())
                    && !title.chars().any(char::is_control) =>
            {
                Some((id, title))
            }
            _ => bail!("Проверьте режим каталога, номер основателя и название из 1–60 символов"),
        };
        // Store::create refuses an existing world. Retrying 'new' after a
        // lost response cannot submit the action again to the original DB.
        let mut sim = Sim::create(db, pack, seed, residents, brain)?;
        if self.catalog == Mode::Off {
            return Ok(sim);
        }
        let settings = serde_json::to_string(&Settings {
            version: 1,
            mode: self.catalog,
        })?;
        sim.store
            .meta_set("net97_catalog", &settings)
            .context("Мир создан, но настройка каталога не сохранена")?;
        if let Some((id, title)) = app {
            let intent = "Создать первое приложение";
            let actions = sim
                .act_now(
                    id,
                    intent,
                    vec![Primitive::CreateWork {
                        work: "app".into(),
                        title: title.clone(),
                    }],
                    sim.world.now,
                )
                .context("Мир создан; проверьте журнал перед повтором")?;
            let action = actions
                .first()
                .context("Мир создан без решения по приложению")?;
            ensure!(action.ok, "Мир создан, работа отклонена: {}", action.note);
            ensure!(
                sim.world.residents.get(&id).is_some_and(|r| r
                    .works
                    .iter()
                    .any(|w| w.kind == "app" && w.title == title && w.published.is_none())),
                "Мир создан, нет подтверждения начала работы"
            );
            eprintln!(
                "Вмешательство: житель №{id} начал приложение, решение судьи: {} мин. Это ещё не работающий сервис.",
                action.minutes
            );
        }
        Ok(sim)
    }
}

/// Local diagnostics on a validated copy. No ability to supply a permission
/// grant or enable an unimplemented app via JSON.
#[derive(Args)]
pub struct Inspect {
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    /// ID текущей копии от хоста (не seed).
    #[arg(long)]
    world_id: String,
    #[arg(long, value_enum, default_value = "ru")]
    lang: Language,
    #[arg(long)]
    query: Option<String>,
}

impl Inspect {
    pub fn run(&self, brain: Brain) -> Result<()> {
        let sim = Sim::open_saved(&self.db, Pack::load(&self.pack)?, brain)?;
        let scope = Scope::current(&sim, &self.world_id)?;
        let plan = scope.inspect(self.lang, self.query.as_deref())?;
        let source = Projection {
            scope: scope.clone(),
            apps: &[],
            accounts: &[],
        };
        let shelf = source.shelf(&scope, self.lang, self.query.as_deref())?;
        let finished = sim
            .world
            .residents
            .values()
            .flat_map(|r| &r.works)
            .filter(|w| w.kind == "app" && w.published.is_some())
            .count();
        let started = sim
            .world
            .residents
            .values()
            .flat_map(|r| &r.works)
            .filter(|w| w.kind == "app" && w.published.is_none())
            .count();
        println!(
            "{}",
            serde_json::to_string_pretty(&serde_json::json!({
                "shelf":shelf, "developer_only":plan,
                "works":{"in_progress":started,"published_not_necessarily_live":finished}
            }))?
        );
        Ok(())
    }
}
