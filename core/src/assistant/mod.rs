//! Local owner experiment. One service, four tasks, no model-supplied actions.
//! Never attach this owner port to HTTP: the caller is the local save owner.
//! A forecast describes an uncertain outcome; only a later R6 turn can teach.
use crate::{
    lab,
    life::{self, Choice},
    pack::Pack,
    time::MIN_PER_DAY,
    world::World,
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::path::Path;

mod ledger;

const UNAVAILABLE: &str = "Источник недоступен";

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
pub enum Service {
    #[serde(rename = "ChatGPT")]
    ChatGpt,
    Gemini,
    Claude,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Task {
    Search,
    Draft,
    Explain,
    Compare,
}

impl Task {
    fn minutes(self) -> i64 {
        match self {
            Self::Search => 5,
            Self::Draft => 12,
            Self::Explain => 8,
            Self::Compare => 10,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Goal {
    Fastest,
    Cheapest,
    Longest,
}

/// A resident may bring conflicting numeric notes. They cannot assert access,
/// add activities, supply a prompt or replace a verified price.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Note {
    pub format: String,
    pub minutes: u16,
    pub price_minor: u32,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Question {
    pub service: Service,
    pub task: Task,
    pub dossier: u32,
    pub subject: String,
    pub formats: Vec<String>,
    pub goal: Goal,
    pub budget_minor: u32,
    pub minutes: u16,
    #[serde(default)]
    pub notes: Vec<Note>,
}

#[derive(Debug, Serialize)]
pub struct Offer {
    pub format: String,
    pub source: String,
    pub minutes: i64,
    pub price_minor: i64,
    pub eligible: bool,
    pub reason: &'static str,
    pub conflicting_notes: Vec<usize>,
    /// Never used to certify learning, price, consent or eligibility.
    pub predicted_gain: f32,
    pub predicted_probability: f32,
    #[serde(skip)]
    free: bool,
}

#[derive(Debug, Serialize)]
pub struct Advice {
    pub actor: u32,
    pub service: Service,
    pub engine: &'static str,
    pub sources: Vec<String>,
    pub task: Task,
    pub offers: Vec<Offer>,
    pub recommendation: Option<String>,
    pub text: String,
    pub caution: &'static str,
    pub reading_minutes: i64,
    pub cannot_read: Option<&'static str>,
    pub cannot_queue: Option<&'static str>,
}

impl Question {
    fn check(&self, actor: u32) -> Result<()> {
        // Check the principal before touching the requested resource; a closed
        // resident and a made-up ID must not be distinguishable.
        ensure!(actor != 0 && self.dossier == actor, UNAVAILABLE);
        ensure!(
            life::SUBJECTS.iter().any(|x| x.0 == self.subject),
            "Нет подтверждённой темы"
        );
        ensure!(
            (1..=lab::FORMATS.len()).contains(&self.formats.len())
                && self
                    .formats
                    .iter()
                    .enumerate()
                    .all(|(i, k)| lab::FORMATS.contains(&k.as_str())
                        && !self.formats[..i].contains(k)),
            "Нужны разные форматы из каталога R6"
        );
        ensure!(
            self.notes.len() <= 12 && self.notes.iter().all(|n| self.formats.contains(&n.format)),
            "Нет источника в запросе"
        );
        ensure!(self.minutes as i64 <= MIN_PER_DAY, "Слишком большой лимит");
        Ok(())
    }
}

/// Ranks only against quoted constraints. No outcome sampling, future events,
/// counterfactual Judge calls, resident IDs or random seeds in the objective.
fn answer(w: &World, actor: u32, q: &Question) -> Result<Advice> {
    q.check(actor)?;
    let t = w.now;
    let r = w
        .residents
        .get(&actor)
        .filter(|r| !r.real && life::available(r, t))
        .ok_or_else(|| anyhow::anyhow!(UNAVAILABLE))?;
    let path = w.paths.get(&actor);
    let reading = q.task.minutes();
    let cannot_read = if reading > i64::from(q.minutes) {
        Some("Не хватает времени на чтение")
    } else if path
        .and_then(|p| p.last_session)
        .is_some_and(|s| t.0 - s.0 < MIN_PER_DAY)
        || path
            .and_then(|p| p.booking.as_ref())
            .is_some_and(|b| b.when >= t && b.when < t.plus_minutes(reading))
    {
        Some("Нет свободного сеанса R6")
    } else {
        None
    };
    let predictions = lab::forecast(w, r, t, &q.subject);
    let mut offers = Vec::with_capacity(q.formats.len());
    for k in &q.formats {
        let index = lab::FORMATS.iter().position(|s| s == k).unwrap();
        let &(_, _, minutes, fee) = life::ACTIVITIES
            .iter()
            .find(|row| row.0 == k)
            .ok_or_else(|| anyhow::anyhow!("Нет тарифа R6"))?;
        let price = life::priced(w, r, t, k, fee);
        let rejection = if minutes + reading > i64::from(q.minutes) {
            Some("Лимит минут с чтением")
        } else if price > i64::from(q.budget_minor) {
            Some("Выше бюджета")
        } else if price > 0 && price > r.cash_minor {
            Some("Недостаточно средств")
        } else {
            None
        };
        let conflicting_notes = q
            .notes
            .iter()
            .enumerate()
            .filter_map(|(i, n)| {
                (n.format == *k
                    && (i64::from(n.price_minor) != price || i64::from(n.minutes) != minutes))
                    .then_some(i + 1)
            })
            .collect();
        offers.push(Offer {
            format: k.clone(),
            source: format!("r6/life/activities/{k}"),
            minutes,
            price_minor: price,
            free: fee == 0,
            eligible: rejection.is_none(),
            reason: rejection.unwrap_or("Укладывается в лимиты"),
            conflicting_notes,
            predicted_gain: predictions[index].gain,
            predicted_probability: predictions[index].probability,
        });
    }
    let selected = offers.iter().filter(|o| o.eligible).min_by_key(|o| {
        let (first, second) = match q.goal {
            Goal::Fastest => (o.minutes, o.price_minor),
            Goal::Cheapest => (o.price_minor, o.minutes),
            Goal::Longest => (-o.minutes, o.price_minor),
        };
        (first, second, &o.format)
    });
    let recommendation = selected.map(|o| o.format.clone());
    let cannot_queue = cannot_read.or_else(|| match selected {
        None => Some("Нет подходящего варианта"),
        Some(o) if !o.free => Some("Платный тариф требует самостоятельного решения"),
        Some(o) if !o.conflicting_notes.is_empty() => {
            Some("Житель хочет перепроверить противоречие")
        }
        _ if path.is_some_and(|p| p.pending.is_some()) => Some("Уже есть ход игрока"),
        _ if r.body.energy < 20. => Some("Житель предпочёл отдохнуть"),
        _ => None,
    });
    let criterion = match q.goal {
        Goal::Fastest => "меньше минут",
        Goal::Cheapest => "меньше расходов",
        Goal::Longest => "больше времени на занятие",
    };
    let mut text = if let Some(o) = selected {
        let label = choice(&o.format, &q.subject).label();
        let quote = format!(
            "{label}: {} мин, {} коп. по текущему тарифу",
            o.minutes, o.price_minor
        );
        match q.task {
            Task::Search => format!("Нашёл: {quote}."),
            Task::Draft => format!(
                "Черновик плана. Сначала сверю условия. Затем выделю время: {quote}. После занятия проверю, что усвоил. Ничего не отправлено."
            ),
            Task::Explain => format!(
                "{quote}. Критерий: {criterion}. {} + {reading} ≤ {} мин; {} ≤ {} коп. Само чтение занимает сеанс досуга.",
                o.minutes, q.minutes, o.price_minor, q.budget_minor
            ),
            Task::Compare => {
                let lines = offers
                    .iter()
                    .map(|x| {
                        format!(
                            "{}: {} мин, {} коп. ({})",
                            x.format, x.minutes, x.price_minor, x.reason
                        )
                    })
                    .collect::<Vec<_>>()
                    .join("; ");
                format!("{lines}. Выбор ({criterion}): {label}.")
            }
        }
    } else {
        "Нет подтверждённого варианта в заданных пределах. См. причины по каждому формату.".into()
    };
    if let Some(o) = selected {
        text.push_str(&format!(
            " Оценка study-v1 для этого занятия: изменение навыка {:+.2}, вероятность прироста свыше 0,01: {:.0}%. Это не результат.",
            o.predicted_gain, o.predicted_probability * 100.
        ));
    }
    if offers.iter().any(|x| !x.conflicting_notes.is_empty()) {
        text.push_str(
            " Заметки расходятся с R6: использован действующий тариф, а не число повторов.",
        );
    }
    Ok(Advice {
        actor,
        service: q.service,
        engine: "Симуляция AI World · локальный подбор R6 + встроенный прогноз study-v1, не внешний сервис",
        sources: vec![
            format!("pack/inflation@{}", t.0),
            format!("self/{actor}/study@{}", t.0),
            lab::VERSION.to_owned(),
        ],
        task: q.task,
        offers,
        recommendation,
        text,
        caution: "Прогноз может ошибаться. Урок не пройден. Консультация расходует сеанс досуга на сутки. Решение о выполнении принимает R6 при следующем ходе.",
        reading_minutes: reading,
        cannot_read,
        cannot_queue,
    })
}

fn choice(format: &str, subject: &str) -> Choice {
    Choice {
        activity: format.into(),
        subject: subject.into(),
        ..Default::default()
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Snapshot {
    pub world_id: String,
    pub actor: u32,
    pub quote: String,
    pub revision: i64,
    pub at_minute: i64,
    pub fingerprint: String,
}

#[derive(Debug, Serialize)]
pub struct Preview {
    pub snapshot: Snapshot,
    pub advice: Advice,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    Read { question: Question },
    Decline { question: Question },
    Queue { question: Question },
    Cancel { queued_seq: i64 },
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub expected: Snapshot,
    pub request_id: u64,
    pub actor: u32,
    pub intent: Intent,
}

#[derive(Debug, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: &'static str,
    pub actor: u32,
    pub request_id: u64,
    pub event_seq: i64,
    pub revision: i64,
    pub cost_minutes: i64,
    pub cost_minor: i64,
    pub replayed: bool,
}

/// Read-only quote for the save owner. The actor comes from the trusted host,
/// never inferred from the request's target dossier.
pub fn preview(db: &Path, pack: &Pack, actor: u32, q: &Question) -> Result<Preview> {
    q.check(actor)?;
    ledger::preview(db, pack, actor, q)
}

/// Deliberate owner intervention, not a browser action or an autonomous call.
/// Reopen the save after use; never keep a second simulator writing to it.
pub fn intervene(db: &Path, pack: &Pack, actor: u32, c: &Command) -> Result<Receipt> {
    ensure!(actor != 0 && actor == c.actor, UNAVAILABLE);
    ensure!(c.request_id != 0, "Нужен ненулевой request_id");
    match &c.intent {
        Intent::Read { question } | Intent::Decline { question } | Intent::Queue { question } => {
            question.check(actor)?
        }
        Intent::Cancel { queued_seq } => ensure!(*queued_seq > 0, "Неверная ссылка на ход"),
    }
    ledger::intervene(db, pack, c)
}

pub(crate) use ledger::verify;
