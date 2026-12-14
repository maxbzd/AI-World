//! Trusted host side. All databases are created here; no input database,
//! provider, path, revision, "accept" flag or model-supplied balance.
use crate::convert::{Draft, NEW_CASH, Plan, convert};
use aiworld_core::{
    casting::CastBrief,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Sex,
    pack::Pack,
    rng::fnv1a,
    sim::{PersonSpec, Sim},
};
use anyhow::{Context, Result, bail, ensure};
use std::{
    collections::{BTreeMap, BTreeSet},
    fmt::Write,
    fs,
    io::ErrorKind,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

struct Temp(PathBuf);

impl Temp {
    fn new() -> Result<Self> {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let dir = std::env::temp_dir().join(format!(
                "aiworld-sketch-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&dir) {
                Ok(()) => return Ok(Self(dir)),
                Err(e) if e.kind() == ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(e.into()),
            }
        }
    }

    fn file(&self) -> PathBuf {
        self.0.join("world.db")
    }

    fn open(&self) -> Result<Sim> {
        Sim::open(&self.file(), pack()?, mind())
    }
}

impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}

fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

pub struct Session {
    pub sim: Sim,
    pub draft: Draft,
    db: Temp, // Drop after Sim (including SQLite handles on Windows).
}

impl Session {
    pub fn new(existing: bool) -> Result<Self> {
        let db = Temp::new()?;
        let mut sim = Sim::create(&db.file(), pack()?, 1401, 0, mind())?;
        sim.store.meta_set("studio", "pending")?;
        if existing {
            for (name, age) in [("Марта Гай", 52), ("Віра Ліс", 39)] {
                sim.add_person(PersonSpec {
                    name: name.into(),
                    sex: Sex::Female,
                    age,
                    district: Some("podilskyi".into()),
                    profession: None,
                    cash_uah: Some(64_500.25),
                    traits: None,
                    about: String::new(),
                    real: false,
                    brief: CastBrief::Realistic,
                })?;
            }
        }
        let mut draft = Draft::from_sim(&sim);
        if existing {
            // A local edit not yet reflected in the server's world digest.
            draft.people[0].portrait.biography = "Марта доглядає сімейний архів.".into();
        }
        Ok(Self { sim, draft, db })
    }

    pub fn request(&self) -> Result<Request> {
        ensure!(
            self.sim.studio_open(),
            "Состав уже утверждён или мир изменился"
        );
        Ok(Request {
            db: self.db.file(),
            draft: self.draft.clone(),
            pack_hash: self.sim.pack.hash,
            revision: format!("{:016x}", self.sim.world.digest()),
        })
    }

    #[cfg(test)]
    pub fn test_db(&self) -> PathBuf {
        self.db.file()
    }

    pub fn reopen(&self) -> Result<Sim> {
        self.db.open()
    }
}

// Capture before asking, not when a response arrives. Same seed/digest in
// two freshly created worlds does not make them the same editing session.
pub struct Request {
    db: PathBuf,
    draft: Draft,
    revision: String,
    pack_hash: u64,
}

impl Request {
    fn check(&self, session: &Session) -> Result<()> {
        let live = session.request()?;
        ensure!(
            self.db == live.db
                && self.revision == live.revision
                && self.pack_hash == live.pack_hash,
            "Мир изменился: запросите новый предпросмотр"
        );
        ensure!(
            self.draft == live.draft,
            "Состав, связи или блокировки изменились: запросите новый предпросмотр"
        );
        // A second handle may have committed a different roster while the
        // original in-memory Sim is still showing the old revision.
        let stored = session.reopen()?;
        ensure!(
            stored.studio_open() && stored.world.digest() == session.sim.world.digest(),
            "Сохранённый мир изменился: запросите новый предпросмотр"
        );
        Ok(())
    }

    pub fn preview(self, session: &Session, response: &[u8]) -> Result<Preview> {
        self.check(session)?;
        let plan = convert(&session.sim, &self.draft, response)?;
        // Never approve a draft that would silently discard an original hero.
        let ids: BTreeSet<_> = self.draft.people.iter().map(|p| p.id).collect();
        ensure!(
            session
                .sim
                .world
                .residents
                .keys()
                .all(|id| ids.contains(id)),
            "Персонаж удалён из исходного состава"
        );
        let scratch = Temp::new()?;
        // Private, committed session; Sim::fork uses VACUUM INTO, including
        // committed WAL data. Copying just the .db file would be incorrect.
        session.sim.fork(&scratch.file(), None)?;
        let mut trial = scratch.open()?;
        let (ledger, balances) = costs(&plan.draft, self.draft.scene.firms.len())?;
        if let Err(e) = plan.draft.start(&mut trial, &self.revision) {
            bail!("Пакет отклонён ядром: {e}\n{ledger}");
        }
        let digest = trial.world.digest();
        drop(trial);
        let replay = scratch.open()?;
        ensure!(
            digest == replay.world.digest(),
            "Черновик изменился после открытия"
        );
        for (id, expected) in balances {
            ensure!(
                replay
                    .world
                    .residents
                    .get(&id)
                    .is_some_and(|r| r.cash_minor == expected),
                "У жителя #{id} после запуска другой остаток"
            );
        }
        let text = describe(&self.draft, &plan, &ledger, &replay)?;
        let mut preview = Preview {
            request: self,
            draft: plan.draft,
            text,
            digest,
            blocked: !plan.questions.is_empty(),
            code: String::new(),
        };
        preview.code = preview.checksum()?;
        Ok(preview)
    }
}

pub struct Preview {
    request: Request,
    draft: Draft,
    text: String,
    digest: u64,
    blocked: bool,
    code: String,
}

impl Preview {
    // A local mix-up guard, not authentication. No client-supplied payload
    // is deserialized or re-resolved into a different roster at approval.
    fn checksum(&self) -> Result<String> {
        let bytes = serde_json::to_vec(&(
            &self.request.revision,
            self.request.pack_hash,
            &self.request.draft,
            &self.draft,
            &self.text,
            self.digest,
            self.blocked,
        ))?;
        Ok(format!("{:016x}", fnv1a(&bytes)))
    }

    pub fn render(&self) -> String {
        let status = if self.blocked {
            "Сначала ответьте на вопросы. Подтверждение закрыто.".into()
        } else {
            format!(
                "Для учебного запуска повторите команду с --approve {}",
                self.code
            )
        };
        format!(
            "Предпросмотр · ревизия {}\n{}Проверено на копии. Исходный мир не изменён.\n{status}",
            self.request.revision, self.text
        )
    }

    pub fn approve(&self, session: &mut Session, code: &str) -> Result<()> {
        self.request.check(session)?;
        ensure!(!self.blocked, "Нужно ответить на вопросы");
        ensure!(
            code == self.code && self.checksum()? == self.code,
            "Код не от этого предпросмотра"
        );
        self.draft.start(&mut session.sim, &self.request.revision)
    }

    pub fn verify_started(&self, sim: &Sim) -> Result<()> {
        ensure!(
            sim.world.digest() == self.digest
                && sim.store.meta_get("studio")?.as_deref() == Some("started"),
            "Записанный мир отличается от предпросмотра"
        );
        Ok(())
    }

    #[cfg(test)]
    pub fn code(&self) -> &str {
        &self.code
    }
}

fn money(minor: i64) -> String {
    format!("{:.2} ₴", minor as f64 / 100.)
}

fn costs(d: &Draft, existing: usize) -> Result<(String, BTreeMap<u32, i64>)> {
    let mut balances: BTreeMap<_, _> = d
        .people
        .iter()
        .map(|p| (p.id, (p.cash * 100.).round() as i64))
        .collect();
    let mut out = format!(
        "Фирмы: {}. У каждой один владелец. Текст досье не создаёт фирму.\n",
        d.scene.firms.len()
    );
    for (i, f) in d.scene.firms.iter().enumerate() {
        let amount = i64::try_from(f.capital)?
            .checked_mul(100)
            .context("Слишком большой капитал")?;
        let balance = balances.get_mut(&f.owner).context("Владелец отсутствует")?;
        let before = money(*balance);
        *balance = balance.checked_sub(amount).context("Проверьте баланс")?;
        writeln!(
            out,
            "  {} «{}» ({}) · #{}: {} − {} = {}{}",
            if i < existing { "была" } else { "+" },
            f.name,
            f.kind,
            f.owner,
            before,
            money(amount),
            money(*balance),
            if *balance < 0 {
                " · дефицит"
            } else {
                ""
            }
        )?;
    }
    Ok((out, balances))
}

fn describe(origin: &Draft, plan: &Plan, ledger: &str, replay: &Sim) -> Result<String> {
    let d = &plan.draft;
    let w = &replay.world;
    ensure!(
        w.residents.len() == d.people.len() && w.businesses.len() == d.scene.firms.len(),
        "Состав или число фирм изменились при запуске"
    );
    let mut out = format!(
        "Люди: {} → {}. Биографии ниже — только текст.\n",
        origin.people.len(),
        d.people.len()
    );
    let mut seen = BTreeMap::new();
    for p in &d.people {
        let r = w.residents.get(&p.id).context("Житель не появился")?;
        let remaining = money(r.cash_minor);
        if let Some(old) = origin.people.iter().find(|x| x.id == p.id) {
            if old.portrait.biography == p.portrait.biography {
                writeln!(
                    out,
                    "  = #{} {} · профиль сохранён · остаток {remaining}",
                    p.id, p.name
                )?;
            } else {
                writeln!(
                    out,
                    "  ~ #{} {} · биография: «{}» → «{}» · остаток {remaining}",
                    p.id, p.name, old.portrait.biography, p.portrait.biography
                )?;
            }
        } else {
            writeln!(
                out,
                "  + {} → #{} {} ({}, {}, {}/{}) · остаток {remaining} · «{}»",
                plan.aliases
                    .get(&p.id)
                    .context("Отсутствует временный ID")?,
                p.id,
                p.name,
                if p.sex == Sex::Female { "ж" } else { "м" },
                p.age,
                p.city,
                p.district,
                p.portrait.biography
            )?;
        }
        if let Some(prev) = seen.insert(p.name.to_lowercase(), p.id) {
            writeln!(
                out,
                "  ! Одинаковые имена: #{prev} и #{} — разные люди.",
                p.id
            )?;
        }
    }
    writeln!(out, "Связи (ребёнок → родитель; ↔ — две отдельные записи):")?;
    if d.scene.links.is_empty() {
        writeln!(out, "  нет")?
    }
    for (i, l) in d.scene.links.iter().enumerate() {
        let old = i < origin.scene.links.len();
        let parent = l.kind.trim().to_lowercase() == "родитель";
        if !parent && i > origin.scene.links.len() {
            let prev = &d.scene.links[i - 1];
            if prev.from == l.to && prev.to == l.from {
                continue;
            }
        }
        let a = w.residents.get(&l.from).context("Нет участника связи")?;
        let b = w.residents.get(&l.to).context("Нет адресата связи")?;
        let (arrow, role) = if parent {
            (
                "→",
                if b.sex == Sex::Female {
                    "мать"
                } else {
                    "отец"
                },
            )
        } else if old {
            ("→", l.kind.as_str())
        } else {
            ("↔", l.kind.as_str())
        };
        writeln!(
            out,
            "  {} #{} {} {arrow} #{} {} ({role}) · {}",
            if old { "=" } else { "+" },
            l.from,
            a.name,
            l.to,
            b.name,
            l.story
        )?;
    }
    // Use the events replayed from the trial, never a biographical claim.
    for (expected, actual) in d.scene.firms.iter().zip(w.businesses.values()) {
        ensure!(
            actual.owner == expected.owner
                && actual.name == expected.name
                && actual.archetype == expected.kind
                && actual.cash_minor == i64::try_from(expected.capital)? * 100,
            "После запуска изменились данные фирмы «{}»",
            expected.name
        );
    }
    out.push_str(ledger);
    writeln!(
        out,
        "Допущения: новые герои без места работы, по {NEW_CASH} ₴; вклад в новую фирму — минимум по отрасли. Шкалы связей заданы кодом."
    )?;
    for note in &plan.assumptions {
        writeln!(out, "  ! {note}")?;
    }
    for question in &plan.questions {
        writeln!(out, "  ? {question}")?;
    }
    Ok(out)
}
