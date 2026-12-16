//! Optional local-owner courses. No independent clock, skill or wallet.
//! Progress is a projection of the R6 journal, not a second saved record.
mod journal;
pub use journal::{Desk, FileOwner, Outcome};

use crate::{
    life::{self, Change, Entry},
    model::{Delta, WorkSchedule},
    rng::{fnv1a, mix},
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MINUTES: i64 = 30;
const SUBJECT: &str = "writing";
const MAX_ID: i64 = (1_i64 << 53) - 1;
const MODULES: u8 = 2;

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Brief {
    pub title: String,
    pub places: u32,
    pub taken: u32,
    pub ticket_minor: u32,
    pub fee_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Publish {
        brief: Brief,
    },
    Close {
        course: i64,
    },
    Pause {
        course: i64,
    },
    Resume {
        course: i64,
    },
    Submit {
        course: i64,
        module: u8,
        copy: String,
        // Price shown before the first accepted assignment, not a spending limit.
        quoted_minor: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Progress {
    pub passed: u8,
    pub attempts: u32,
    pub paused: bool,
    pub last_attempt: Option<i64>,
    pub completed_at: Option<i64>,
    pub paid_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub seq: i64,
    pub course: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub passed: Option<bool>,
    pub feedback: String,
    pub progress: Option<Progress>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub(crate) request: Request,
    pub(crate) receipt: Receipt,
    pub(crate) effects: Vec<(u32, Delta)>,
}

#[derive(Clone, Debug, Serialize)]
pub struct Course {
    pub id: i64,
    pub service_key: String,
    pub platform: String,
    pub teacher: Option<u32>,
    #[serde(skip_serializing_if = "withdrawn")]
    pub brief: Brief,
}

fn withdrawn(brief: &Brief) -> bool {
    brief.places == 0
}

impl Course {
    fn built_in(id: i64) -> Option<Self> {
        let (service, label, title) = match id {
            1 => ("khan_academy", "Khan Academy", "Ясная афиша · самопроверка"),
            2 => ("coursera", "Coursera", "Ясная афиша · разбор редактора"),
            _ => return None,
        };
        Some(Self {
            id,
            service_key: service.into(),
            platform: label.into(),
            teacher: None,
            brief: Brief {
                title: title.into(),
                places: 36,
                taken: 11,
                ticket_minor: 12345,
                fee_minor: 0,
            },
        })
    }

    fn author(id: i64, teacher: u32, brief: &Brief) -> Self {
        Self {
            id,
            teacher: Some(teacher),
            platform: "Курс жителя".into(),
            service_key: "resident_course".into(),
            brief: brief.clone(),
        }
    }

    // The lesson explains a transferable rule, not the answer to this brief.
    fn lesson(&self, part: u8) -> String {
        let (concept, sample) = if part == 1 {
            (
                "Остаток мест. Читатель решает, успеет ли записаться. Назовите число свободных мест, а не размер зала. Из общего числа вычтите уже занятые.",
                "Редактор: в зале на 12 мест забронировано 5. Строка «Мест: 12» верна, но бесполезна. Лучше: «Свободно: 7».",
            )
        } else {
            (
                "Цена за пару. Сразу назовите итог для двух гостей. Умножьте цену в копейках на два и отделите последние две цифры запятой. Сохраните конечный ноль.",
                "Редактор: два билета по 505 коп. стоят 1010 коп. Пишите «За двоих: 10,10 грн», а не цену одного билета.",
            )
        };
        if self.id == 1 {
            concept.into()
        } else {
            format!("{concept} {sample}")
        }
    }
    fn topic(&self, part: u8) -> (String, String) {
        let b = &self.brief;
        if part == 1 {
            (
                format!(
                    "Уточните остаток: в зале {} мест, занято {}. Подпись: «Свободно: N».",
                    b.places, b.taken
                ),
                format!("Свободно: {}", b.places - b.taken),
            )
        } else {
            let price = b.ticket_minor * 2;
            (
                format!(
                    "Два билета по {} коп. каждый. Строка афиши: «За двоих: N,KK грн» (две цифры копеек).",
                    b.ticket_minor
                ),
                format!("За двоих: {},{:02} грн", price / 100, price % 100),
            )
        }
    }
    fn feedback(&self, part: u8, ok: bool) -> String {
        if ok {
            return if part == MODULES {
                "Афиша проверена. Программа завершена."
            } else {
                "Факт и формат верны. Открылся следующий модуль."
            }
            .into();
        }
        if self.id == 1 {
            return "Подпись неверна. Перечитайте условие и попробуйте ещё раз.".into();
        }
        if part == 1 {
            "Вычтите занятые места из вместимости; укажите только остаток и подпись.".into()
        } else {
            "Сначала удвойте цену в копейках. Затем отделите две последние цифры запятой.".into()
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct School {
    programs: BTreeMap<i64, Course>,
    closed: BTreeSet<i64>,
    reservation: BTreeMap<u32, i64>,
    progress: BTreeMap<(u32, i64), Progress>,
    // Retry index is private and scoped to the existing journal.
    seen: BTreeMap<String, (Request, Receipt)>,
}

impl School {
    // Standalone R6 guard; the joint host must reserve the identical
    // interval in #95, not another consecutive half-hour.
    pub(crate) fn after_lesson(&self, id: u32, t: SimTime) -> SimTime {
        match self.reservation.get(&id) {
            Some(&start) if t.0 >= start => SimTime(t.0.max(start.saturating_add(MINUTES))),
            _ => t,
        }
    }

    pub(crate) fn conflict(&self, id: u32, t: SimTime) -> Option<crate::model::ResolvedAction> {
        if self.after_lesson(id, t) == t {
            return None;
        }
        let mut denied = crate::model::ResolvedAction::new(crate::model::Primitive::Noop);
        denied.note = "В это время идёт учебное занятие".into();
        Some(denied)
    }

    fn course(&self, id: i64) -> Option<Course> {
        Course::built_in(id).or_else(|| self.programs.get(&id).cloned())
    }

    pub(crate) fn digest(&self, base: u64) -> u64 {
        if self.seen.is_empty() {
            return base;
        }
        mix(
            base,
            fnv1a(&serde_json::to_vec(&self.seen).expect("course receipts serialize")),
        )
    }

    pub(crate) fn apply(&mut self, r: &Record) {
        let q = &r.request;
        let id = r.receipt.course;
        if r.receipt.cost_minutes > 0 {
            self.reservation.insert(q.actor, q.expected_minute);
        }
        match &q.action {
            Action::Publish { brief } => {
                self.programs.insert(id, Course::author(id, q.actor, brief));
            }
            Action::Close { .. } => {
                self.closed.insert(id);
            }
            _ => {
                if let Some(p) = &r.receipt.progress {
                    self.progress.insert((q.actor, id), p.clone());
                }
            }
        }
        self.seen
            .insert(q.request_id.clone(), (q.clone(), r.receipt.clone()));
    }
}

fn user(w: &World, id: u32, at: SimTime) -> Result<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| life::available(r, at) && r.age(at) >= 18 && !r.real)
        .context("Unavailable")
}

fn clean(s: &str, max: usize) -> bool {
    !s.is_empty()
        && s.trim() == s
        && s.chars().count() <= max
        && !s
            .chars()
            .any(|c| c.is_control() || matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
}

fn slot(w: &World, r: &Resident, t: SimTime) -> Result<()> {
    let from = t.minute_of_day();
    let end = from + MINUTES;
    ensure!(from >= 7 * 60 && end <= 23 * 60, "Asleep");
    let work = r
        .occupation
        .as_ref()
        .map(|o| o.schedule)
        .unwrap_or(if r.profession.is_some() {
            WorkSchedule::FullTime
        } else {
            WorkSchedule::Freelance
        })
        .minutes(t);
    let study = if r.studying.is_some() && t.weekday() < 5 {
        150
    } else {
        0
    };
    ensure!(
        work + study == 0 || end <= 540 || from >= 540 + work + study,
        "Shift"
    );
    if let Some(p) = w.paths.get(&r.id) {
        ensure!(
            !p.last_session.is_some_and(|s| t.0 - s.0 < MIN_PER_DAY),
            "Busy"
        );
        ensure!(
            !p.booking
                .as_ref()
                .is_some_and(|b| t.0 < b.when.0.saturating_add(90) && t.0 + MINUTES > b.when.0),
            "Meeting"
        );
        ensure!(
            !p.skills
                .get(SUBJECT)
                .is_some_and(|s| s.at > t || s.attempts == u32::MAX),
            "Unavailable"
        );
    }
    Ok(())
}

// A failed exercise still occupies a real leisure session; no hidden skill delta.
fn occupied(t: SimTime, note: &str) -> Delta {
    life::delta(Change::Session {
        entry: Entry {
            at: t,
            activity: "practice".into(),
            subject: SUBJECT.into(),
            minutes: MINUTES,
            note: note.into(),
            change: 0.,
        },
        skill: None,
        strain: 0.,
        social: 0.,
    })
}

impl Request {
    fn plan(&self, w: &World, t: SimTime, seq: i64) -> Result<Record> {
        let token = |s: &str| {
            !s.is_empty()
                && s.len() <= 64
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'))
        };
        ensure!(token(&self.world_id) && token(&self.request_id), "Invalid");
        ensure!(
            (2..=MAX_ID - 2).contains(&seq)
                && self.expected_revision == seq - 1
                && self.expected_minute == t.0,
            "Stale"
        );
        let s = &w.school;
        ensure!(!s.seen.contains_key(&self.request_id), "Conflict");
        let actor = self.actor;
        let r = user(w, actor, t)?;
        let mut effects = Vec::new();
        let mut row = Receipt {
            seq,
            course: 0,
            cost_minutes: 0,
            amount_minor: 0,
            passed: None,
            feedback: String::new(),
            progress: None,
        };
        match &self.action {
            Action::Publish { brief: b } => {
                ensure!(
                    clean(&b.title, 90)
                        && (2..=100_000).contains(&b.places)
                        && b.taken <= b.places - 2
                        && (1..=10_000_000).contains(&b.ticket_minor)
                        && (0..=1_000_000).contains(&b.fee_minor),
                    "Invalid"
                );
                ensure!(
                    s.programs
                        .values()
                        .filter(|c| c.teacher == Some(actor))
                        .count()
                        < 32,
                    "CourseLimit"
                );
                slot(w, r, t)?;
                row.course = seq + 2;
                row.cost_minutes = MINUTES;
                row.feedback = "Программа опубликована. Преподаватель записал два задания.".into();
                effects.push((actor, occupied(t, "Подготовка учебного занятия")));
            }
            Action::Close { course } => {
                ensure!(
                    s.programs
                        .get(course)
                        .is_some_and(|p| p.teacher == Some(actor))
                        && !s.closed.contains(course),
                    "Unavailable"
                );
                row.course = *course;
                row.feedback = "Программа снята. Предыдущие результаты сохранены.".into();
            }
            Action::Pause { course } | Action::Resume { course } => {
                let mut p = s
                    .progress
                    .get(&(actor, *course))
                    .cloned()
                    .context("NotStarted")?;
                let pause = matches!(self.action, Action::Pause { .. });
                ensure!(
                    p.completed_at.is_none() && p.paused != pause && !s.closed.contains(course),
                    "Unavailable"
                );
                p.paused = pause;
                row.progress = Some(p);
                row.course = *course;
                row.feedback = if pause {
                    "Занятия приостановлены. Зачёты и оплата сохранены."
                } else {
                    "Продолжайте с сохранённого модуля."
                }
                .into();
            }
            Action::Submit {
                course,
                module,
                copy,
                quoted_minor,
            } => {
                let c = s.course(*course).context("Unavailable")?;
                ensure!(
                    !s.closed.contains(course) && c.teacher != Some(actor),
                    "Unavailable"
                );
                if let Some(id) = c.teacher {
                    user(w, id, t)?;
                }
                let mut p = s
                    .progress
                    .get(&(actor, *course))
                    .cloned()
                    .unwrap_or_default();
                ensure!(
                    !p.paused
                        && p.completed_at.is_none()
                        && *module == p.passed + 1
                        && *module <= MODULES,
                    "WrongStep"
                );
                ensure!(clean(copy, 100), "Invalid");
                let due = if p.passed == 0 { c.brief.fee_minor } else { 0 };
                ensure!(due == *quoted_minor, "PriceChanged");
                slot(w, r, t)?;
                let ok = copy == &c.topic(*module).1;
                let effect = if ok {
                    if due > 0 {
                        let teacher = c.teacher.context("MissingTeacher")?;
                        ensure!(r.cash_minor >= due, "InsufficientFunds");
                        ensure!(
                            w.residents[&teacher].cash_minor.checked_add(due).is_some(),
                            "Overflow"
                        );
                        effects.push((actor, Delta::Cash { amount: -due }));
                        effects.push((teacher, Delta::Cash { amount: due }));
                        row.amount_minor = due;
                        p.paid_minor = due;
                    }
                    p.passed += 1;
                    if p.passed == MODULES {
                        p.completed_at = Some(t.0);
                    }
                    life::experience(
                        w,
                        r,
                        t,
                        SUBJECT,
                        if c.id == 1 { "practice" } else { "mentor" },
                        MINUTES,
                    )
                } else {
                    occupied(t, "Редактура: требуется исправление")
                };
                effects.push((actor, effect));
                p.attempts = p.attempts.checked_add(1).context("Overflow")?;
                p.last_attempt = Some(t.0);
                row.progress = Some(p);
                row.course = *course;
                row.cost_minutes = MINUTES;
                row.passed = Some(ok);
                row.feedback = c.feedback(*module, ok);
            }
        }
        Ok(Record {
            request: self.clone(),
            receipt: row,
            effects,
        })
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, t: SimTime, seq: i64) -> Result<()> {
        ensure!(
            self.request.plan(w, t, seq)? == *self,
            "Invalid course receipt"
        );
        Ok(())
    }
}
