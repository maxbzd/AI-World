//! Synchronous, single-file owner API for a stopped simulation. No new tables.
//! The host selects the file and the person. A request cannot select either.
use super::*;
use crate::{events::Event, pack::Pack, store::Store};
use std::{
    path::{Path, PathBuf},
    time::UNIX_EPOCH,
};

#[derive(Debug, Clone, Serialize)]
pub struct Card {
    pub course: Course,
    pub progress: Progress,
    pub modules: u8,
    pub next_lesson: Option<String>,
    pub next_exercise: Option<String>,
    pub quoted_minor: i64,
    pub open: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct Desk {
    pub world_id: String,
    pub revision: i64,
    pub now_minute: i64,
    pub actor: u32,
    pub simulation: bool,
    pub writing: f32,
    pub minutes_per_attempt: i64,
    pub cards: Vec<Card>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: String,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub receipt: Option<Receipt>,
}

impl Outcome {
    fn rejected(revision: i64, reason: &str) -> Self {
        Self {
            accepted: false,
            reason: reason.into(),
            revision,
            event_refs: vec![],
            cost_minutes: 0,
            amount_minor: 0,
            receipt: None,
        }
    }
    fn applied(revision: i64, receipt: Receipt, repeated: bool) -> Self {
        Self {
            accepted: true,
            reason: if repeated { "Replayed" } else { "Applied" }.into(),
            revision,
            event_refs: vec![receipt.seq],
            cost_minutes: if repeated { 0 } else { receipt.cost_minutes },
            amount_minor: if repeated { 0 } else { receipt.amount_minor },
            receipt: Some(receipt),
        }
    }
}

pub struct FileOwner {
    db: PathBuf,
    pack_hash: u64,
    actor: u32,
    world_id: String,
}

fn file_key(db: &Path) -> Result<String> {
    // Not an authentication token. Reject stale commands on another profile,
    // even if the second copy has the same seed, clock and number of rows.
    let path = db.canonicalize()?;
    let created = path
        .metadata()?
        .created()?
        .duration_since(UNIX_EPOCH)?
        .as_nanos();
    Ok(format!(
        "learn-{:016x}-{created:x}",
        fnv1a(path.as_os_str().as_encoded_bytes())
    ))
}

struct Snapshot {
    world: World,
    seq: i64,
    occupied_until: i64,
}

impl FileOwner {
    pub fn open(db: &Path, pack: &Pack, actor: u32, enabled: bool) -> Result<Self> {
        ensure!(enabled, "Disabled");
        Ok(Self {
            db: db.canonicalize()?,
            actor,
            pack_hash: pack.hash,
            world_id: file_key(db)?,
        })
    }

    // Keep one SQLite snapshot until either the single journal insert commits
    // or the connection drops. A concurrent writer can make us stale, not split
    // an exercise and its payment. No model or scheduler is run by this path.
    fn transact<T>(&self, f: impl FnOnce(&Store, Snapshot) -> Result<T>) -> Result<T> {
        ensure!(file_key(&self.db)? == self.world_id, "WrongWorld");
        let store = Store::open(&self.db)?;
        store.begin()?;
        ensure!(
            store.meta_get("studio")?.as_deref() != Some("pending"),
            "Draft"
        );
        let mut saved = store.saved_replay()?;
        let mut world = World::default();
        let mut seq = 0;
        let mut occupied_until = 0;
        store.visit_events(|n, t, event| {
            if let Event::WorldCreated { pack_hash, .. } = &event {
                ensure!(*pack_hash == self.pack_hash, "PackMismatch");
            }
            if let Event::ActionResolved { id, actions, .. } = &event
                && *id == self.actor
            {
                let end = actions
                    .iter()
                    .fold(t.0, |m, a| m.saturating_add(a.minutes.max(0)));
                if end > t.0 {
                    occupied_until = occupied_until.max(end);
                }
            }
            if let Event::Effects { effects, .. } = &event {
                for (id, delta) in effects {
                    if *id == self.actor
                        && let Delta::Life { record } = delta
                        && matches!(record.as_ref(), Change::Calendar { attended: true, .. })
                    {
                        occupied_until = occupied_until.max(t.0.saturating_add(90));
                    }
                }
            }
            saved.apply(&mut world, n, t, &event)?;
            seq = n;
            Ok(())
        })?;
        saved.finish(&mut world)?;
        ensure!(file_key(&self.db)? == self.world_id, "WrongWorld");
        let result = f(
            &store,
            Snapshot {
                world,
                seq,
                occupied_until,
            },
        )?;
        store.commit()?;
        Ok(result)
    }

    /// Deliberately narrower than the learner's desk. No assessment, exercise
    /// or syllabus leaves the owner boundary for a heading-only preview.
    pub fn titles(&self) -> Result<BTreeMap<i64, String>> {
        Ok(self
            .desk()?
            .cards
            .into_iter()
            .filter(|c| c.open)
            .map(|c| {
                (
                    c.course.id,
                    format!("{} · {}", c.course.platform, c.course.brief.title),
                )
            })
            .collect())
    }

    pub fn desk(&self) -> Result<Desk> {
        self.transact(|_, snap| {
            let w = &snap.world;
            let actor = self.actor;
            let r = user(w, actor, w.now)?;
            let s = &w.school;
            let cards = [1, 2]
                .into_iter()
                .chain(s.programs.keys().copied())
                .filter_map(|id| {
                    let mut course = s.course(id)?;
                    let open = !s.closed.contains(&id)
                        && course.teacher.is_none_or(|t| user(w, t, w.now).is_ok());
                    if !open
                        && course.teacher != Some(actor)
                        && !s.progress.contains_key(&(actor, id))
                    {
                        return None;
                    }
                    // Retain earned progress, not the withdrawn brief or its author.
                    if !open && course.teacher != Some(actor) {
                        course.teacher = None;
                        course.brief = Brief {
                            title: "Снятая программа".into(),
                            places: 0,
                            taken: 0,
                            ticket_minor: 0,
                            fee_minor: 0,
                        };
                    }
                    let progress = s.progress.get(&(actor, id)).cloned().unwrap_or_default();
                    let next_exercise = (open
                        && !progress.paused
                        && progress.completed_at.is_none()
                        && course.teacher != Some(actor))
                    .then(|| course.topic(progress.passed + 1).0);
                    let quoted_minor = if progress.passed == 0 {
                        course.brief.fee_minor
                    } else {
                        0
                    };
                    let next_lesson = next_exercise
                        .as_ref()
                        .map(|_| course.lesson(progress.passed + 1));
                    Some(Card {
                        modules: MODULES,
                        next_lesson,
                        course,
                        progress,
                        next_exercise,
                        quoted_minor,
                        open,
                    })
                })
                .collect();
            Ok(Desk {
                world_id: self.world_id.clone(),
                revision: snap.seq,
                now_minute: w.now.0,
                actor,
                simulation: true,
                writing: life::effective(w, r, SUBJECT, w.now),
                minutes_per_attempt: MINUTES,
                cards,
            })
        })
    }

    pub fn submit(&self, req: Request) -> Result<Outcome> {
        if req.world_id != self.world_id || req.actor != self.actor {
            return Ok(Outcome::rejected(0, "WrongWorldOrActor"));
        }
        self.transact(|store, snap| {
            let w = &snap.world;
            let seq = snap.seq;
            let no = |reason: &str| Ok(Outcome::rejected(seq, reason));
            if let Some((original, receipt)) = w.school.seen.get(&req.request_id) {
                if original != &req {
                    return no("Conflict");
                }
                return Ok(Outcome::applied(seq, receipt.clone(), true));
            }
            let next = seq.checked_add(1).context("Overflow")?;
            let record = match req.plan(w, w.now, next) {
                Ok(record) => record,
                Err(e) => return no(&e.to_string()),
            };
            if record.receipt.cost_minutes > 0 && snap.occupied_until > w.now.0 {
                return no("Busy");
            }
            let receipt = record.receipt.clone();
            let event = Event::LearnV1 {
                record: Box::new(record),
            };
            ensure!(store.append(w.now, &event)? == next, "Revision changed");
            Ok(Outcome::applied(next, receipt, false))
        })
    }
}
