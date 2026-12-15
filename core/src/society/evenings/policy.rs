//! An opt-in offline policy, not an extra scheduler. Residents can only
//! choose actions in their own reflection slot, from their own perspective.
use super::*;
use crate::{
    mind::{ReflectResponse, ResidentView},
    model::WakeReason,
    rng::Rng,
};

pub fn evening_step(v: &ResidentView, reason: WakeReason, mut rng: Rng) -> Option<ReflectResponse> {
    use Action::*;
    if !matches!(reason, WakeReason::Weekly | WakeReason::Message) {
        return None;
    }
    let step = |wish: &str, p| {
        Some(ReflectResponse {
            lookup: None,
            thought: wish.to_owned(),
            intents: vec![wish.to_owned()],
            actions: vec![vec![p]],
        })
    };
    let act = |wish, action| step(wish, Primitive::Society { action });
    let s = &v.society;
    // A copied brief is not evidence of a group mandate.
    for o in s.orders.iter().filter(|o| o.evening.is_some()) {
        let d = &o.deal;
        let deal = d.id;
        let terms = d.terms();
        match d.phase {
            Phase::Offered if terms.author != v.id => {
                if d.worker == v.id && (terms.fee < 250 || v.energy < 25. || !rng.chance(0.85))
                    || d.buyer == v.id && (terms.fee > 300 || terms.days > 14 || v.cash_uah < 900.)
                {
                    return act("Не могу согласиться на эти условия.", Cancel { deal });
                }
                return act("Цена и срок подготовки меня устраивают.", Accept { deal });
            }
            Phase::Working if d.worker == v.id && v.energy >= 25. => {
                let text = if d.feedback.is_some() {
                    "05 19:00;13 20:00;26 19:00"
                } else if v.job.is_some() {
                    "03 19:00;12 20:00;24 21:00"
                } else {
                    "03 18:00;12 19:30;24 20:00"
                };
                return act(
                    "Разнесу три встречи по разным неделям.",
                    Deliver {
                        deal,
                        text: text.into(),
                    },
                );
            }
            Phase::Delivered
                if d.buyer == v.id
                    && terms.fee <= 300
                    && v.cash_uah >= terms.fee as f64 + 600.
                    && d.result
                        .as_deref()
                        .and_then(|text| timetable(text, SimTime(0)))
                        .is_some() =>
            {
                return act(
                    "Проверил три разные даты. Оплачу из своих средств.",
                    Pay { deal },
                );
            }
            _ => {}
        }
    }
    if reason != WakeReason::Weekly || v.age < 14 {
        return None;
    }
    for p in &s.evenings {
        let plan = p.plan;
        if p.can_attend && v.energy >= 20. && rng.chance(if p.mine { 0.8 } else { 0.25 }) {
            return act(
                "Могу посвятить встрече двадцать минут.",
                EveningSession { plan },
            );
        }
        let Some(c) = s.councils.iter().find(|c| c.group == p.group) else {
            continue;
        };
        let group = c.group;
        if p.can_commission
            && v.age >= 18
            && v.cash_uah >= 900.
            && rng.chance(0.2 + 0.45 * v.traits.conscientiousness as f64)
            && let Some(person) = v.people.iter().find(|x| {
                x.age >= 18
                    && x.closeness >= 0.15
                    && !c.team.contains(&x.id)
                    && s.orders.iter().all(|o| o.deal.peer(v.id) != x.id)
            })
        {
            return act(
                "Я за и могу сам оплатить подготовку расписания.",
                Commission {
                    plan,
                    to: person.id,
                    fee: 300,
                    days: 14,
                },
            );
        }
        if !p.closed && !p.left && p.outcome == Outcome::Voting && c.can_vote {
            let yes = rng.chance(if p.mine { 0.85 } else { 0.3 });
            if !yes && rng.chance(0.12) {
                return step(
                    "Такой формат мне не подходит. Выйду из клуба.",
                    Primitive::LeaveGroup { group },
                );
            }
            return act(
                if yes {
                    "Поддержу идею, это ещё не заказ."
                } else {
                    "Мне удобнее днём. Возражаю."
                },
                Vote { group, yes },
            );
        }
    }
    for c in &s.councils {
        let group = c.group;
        if c.mission.is_none()
            || c.members < 2
            || s.evenings.iter().any(|p| p.group == group)
            || matches!(c.outcome, Some(Outcome::Voting | Outcome::Approved))
        {
            continue;
        }
        let needs = s.needs.iter().find(|n| n.group == group);
        if needs.is_some_and(|n| n.count >= 2) && rng.chance(0.75) {
            return act(
                "Нескольким соседям неудобно днём. Предложу вечерний кружок.",
                EveningMotion {
                    group,
                    funding: Funding::Open,
                },
            );
        }
        if !needs.is_some_and(|n| n.mine) && v.job.is_some() && rng.chance(0.45) {
            return act("Работаю днём. Спрошу про вечера.", EveningNeed { group });
        }
    }
    None
}
