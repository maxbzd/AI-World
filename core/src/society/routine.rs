//! An optional policy for real R6 deals. A typed offer, not a matching string,
//! freezes the buyer's requirements. A delivery is a bid for review, not a sale.
use super::{Action, Deal, Id, MIN_PER_DAY, Metric, Phase, Progress, SimTime};
use serde::{Deserialize, Serialize};

mod policy;
pub(crate) use policy::{offer, respond};

#[cfg(test)]
mod tests;

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    metric: Metric,
    since: SimTime,
    behind: bool,
    // Rounded planning target, not the buyer's exact income, bank or balance.
    reserve: u32,
}

const MAX_FEE: u32 = 300;
const RESERVE_LABEL: &str = "По неделям (₴): ";

// Each row has two fixed fields and a choice of two incompatible third fields.
// A question is the field's value, not a label supplied separately by the worker.
struct Interview {
    topic: &'static str,
    prompts: [&'static str; 4],
    fields: [&'static str; 4],
}

fn interview(goal: Metric) -> Option<Interview> {
    Some(match goal {
        Metric::Skill => Interview {
            topic: "об учёбе",
            prompts: [
                "Где в районе можно освоить ремесло?",
                "Какое задание вам доверили на первом занятии?",
                "В какие дни мастер принимает новичков?",
                "Что помогло наверстать пропущенный урок без доплаты?",
            ],
            fields: [
                "место учёбы",
                "первое задание",
                "расписание",
                "как наверстать пропуск",
            ],
        },
        Metric::Fitness => Interview {
            topic: "о прогулках",
            prompts: [
                "Откуда начинается ваш пеший маршрут?",
                "Сколько минут занимает весь круг?",
                "В какое время на дорожке меньше людей?",
                "Где сойти с круга пораньше, если не хватает сил?",
            ],
            fields: [
                "старт маршрута",
                "длительность",
                "тихий час",
                "короткий путь",
            ],
        },
        Metric::Friends => Interview {
            topic: "о знакомстве с соседями",
            prompts: [
                "Где соседи собираются вместе?",
                "С каких слов вы начали первый разговор?",
                "Как часто повторяются встречи?",
                "К кому обратиться, если прийти одному неловко?",
            ],
            fields: [
                "место встречи",
                "начало разговора",
                "частота",
                "помощь новичку",
            ],
        },
        Metric::Cash => return None,
    })
}

// The policy knows the date, the judge also knows minutes. Require full
// calendar days so both reject a partial final week, including at midnight.
fn enough_days(p: &Progress, t: SimTime, days: i64) -> bool {
    t.plus_days(days).0.div_euclid(MIN_PER_DAY) < p.plan.due.0.div_euclid(MIN_PER_DAY)
}

impl Request {
    fn wanted(p: &Progress, today: SimTime) -> Option<Self> {
        if p.overdue || p.current >= p.plan.target {
            return None;
        }
        // Leave a full working period before the four-week plan would start.
        let cash = p.plan.metric == Metric::Cash;
        if !enough_days(p, today, if cash { 40 } else { 12 }) {
            return None;
        }
        let reserve = if cash {
            let gap = p.plan.target.checked_sub(p.current)?;
            let units = u32::try_from(gap).ok()?.checked_add(MAX_FEE)?.div_ceil(100);
            // R6's smallest possible bank deposit is 100 UAH. Don't
            // recommend four contributions of 160/80/80/80.
            if units < if p.current < p.expected { 5 } else { 4 } {
                return None;
            }
            units.checked_mul(100)?
        } else {
            0
        };
        Some(Self {
            metric: p.plan.metric,
            since: p.plan.since,
            behind: p.current < p.expected,
            reserve,
        })
    }

    // Do not move the goalposts after a delivery. A completed or superseded
    // goal can be a reason to refuse the order, never to require free extras.
    fn relevant(self, progress: Option<&Progress>, t: SimTime) -> bool {
        progress.is_some_and(|p| {
            p.plan.metric == self.metric
                && p.plan.since == self.since
                && p.current < p.plan.target
                && t < p.plan.due
                && (self.metric != Metric::Cash || enough_days(p, t, 28))
        })
    }

    fn brief(self) -> String {
        if let Some(q) = interview(self.metric) {
            format!(
                "Интервью с новым жителем {}. Три вопроса: {}, {}, {}.",
                q.topic,
                q.fields[0],
                q.fields[1],
                q.fields[2 + usize::from(self.behind)]
            )
        } else {
            let ratio = if self.behind {
                "первый взнос двойной, остальные равны"
            } else {
                "все взносы равны"
            };
            format!(
                "План бытового резерва на 4 недели, всего {} ₴: {ratio}. Формат: {RESERVE_LABEL}а; б; в; г.",
                self.reserve
            )
        }
    }

    fn as_offer(self, to: Id) -> Action {
        Action::Offer {
            to,
            brief: self.brief(),
            fee: 250,
            days: 10,
        }
    }

    fn draft(self, careful: bool) -> String {
        // A first pass under time pressure uses a regular schedule. Reading
        // the details matters if the buyer is already behind their goal.
        let recover = self.behind && careful;
        if let Some(q) = interview(self.metric) {
            [
                q.prompts[0],
                q.prompts[1],
                q.prompts[2 + usize::from(recover)],
            ]
            .join(" ")
        } else {
            let n = self.reserve / if recover { 5 } else { 4 };
            format!("{RESERVE_LABEL}{}; {n}; {n}; {n}", self.reserve - 3 * n)
        }
    }

    /// The same content test for the customer, payment guard and lab swaps.
    /// No attribution, deal number, client identity or free-form 'ok' flag.
    pub fn inspect(self, text: &str) -> Result<(), String> {
        if let Some(q) = interview(self.metric) {
            let parts: Vec<_> = text.trim().split_inclusive('?').map(str::trim).collect();
            for i in [0, 1, 2 + usize::from(self.behind)] {
                if !parts.contains(&q.prompts[i]) {
                    return Err(format!(
                        "Нет вопроса по теме «{}». Замените лишний.",
                        q.fields[i]
                    ));
                }
            }
            if parts.len() != 3 {
                return Err("Оставьте только три согласованных вопроса.".into());
            }
            return Ok(());
        }
        let Some([a, b, c, d]) = amounts(text) else {
            return Err(format!(
                "Нужны четыре положительные суммы: {RESERVE_LABEL}а; б; в; г."
            ));
        };
        if [a, b, c, d].into_iter().any(|x| x < 100) {
            return Err("Минимальный взнос в банке — 100 ₴.".into());
        }
        if u64::from(a) + u64::from(b) + u64::from(c) + u64::from(d) != u64::from(self.reserve) {
            return Err(format!("Сумма взносов должна быть {} ₴.", self.reserve));
        }
        if b != c || c != d || u64::from(a) != u64::from(b) * if self.behind { 2 } else { 1 } {
            return Err(if self.behind {
                "Первый взнос должен быть вдвое больше каждого из трёх одинаковых следующих."
            } else {
                "Разделите резерв на четыре равных взноса."
            }
            .into());
        }
        Ok(())
    }
}

fn amounts(text: &str) -> Option<[u32; 4]> {
    let mut parts = text.trim().strip_prefix(RESERVE_LABEL)?.split(';');
    let mut values = [0u32; 4];
    for n in &mut values {
        let s = parts.next()?.trim();
        if !s.bytes().all(|c| c.is_ascii_digit()) || s.starts_with('0') {
            return None;
        }
        *n = s.parse().ok()?;
    }
    parts.next().is_none().then_some(values)
}

pub(super) fn normalize(op: &Action) -> Option<Action> {
    if let Action::Routine { to, request } = op {
        Some(request.as_offer(*to))
    } else {
        None
    }
}

// A second Strategy at the same clock minute must not take ownership
// of a still-open order. Other strategies and normal orders are unchanged.
pub(super) fn aliases_goal(d: &Deal, id: Id, metric: Metric, t: SimTime) -> bool {
    d.buyer == id
        && d.open(t)
        && d.routine
            .is_some_and(|r| r.metric == metric && r.since == t)
}

pub(super) fn check_offer(
    request: Request,
    progress: Option<&Progress>,
    t: SimTime,
) -> Result<(), &'static str> {
    if !policy::enabled() {
        return Err("Бытовые заказы отключены");
    }
    if progress.and_then(|p| Request::wanted(p, t)) != Some(request) {
        return Err("Задача не совпадает с текущей целью");
    }
    Ok(())
}

pub(super) fn check_terms(
    d: &Deal,
    op: &Action,
    progress: Option<&Progress>,
    now: SimTime,
) -> Result<(), &'static str> {
    let Some(req) = d.routine else { return Ok(()) };
    match op {
        Action::Counter { fee, days, .. } if *fee > MAX_FEE || *days > 14 => {
            Err("Не больше 300 ₴ и 14 дней")
        }
        Action::Cancel { .. } => Ok(()),
        _ if now >= d.due => Err("Срок этапа истёк"),
        Action::Accept { .. } | Action::Revise { .. } | Action::Pay { .. }
            if !req.relevant(progress, now) =>
        {
            Err("Заказ больше не нужен для этой цели")
        }
        Action::Revise { feedback, .. } if d.phase == Phase::Delivered => {
            if req
                .inspect(d.result.as_deref().unwrap_or(""))
                .err()
                .as_ref()
                != Some(feedback)
            {
                return Err("Укажите конкретное несоответствие условиям");
            }
            Ok(())
        }
        Action::Pay { .. } if d.phase == Phase::Delivered => req
            .inspect(d.result.as_deref().unwrap_or(""))
            .map_err(|_| "Работа не отвечает условиям заказа"),
        _ => Ok(()),
    }
}
