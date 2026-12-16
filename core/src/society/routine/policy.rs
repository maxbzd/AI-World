//! Use only the participant's view. Neither a valid result nor a counter-offer
//! moves money: both require a subsequent voluntary customer action.
use super::*;
use crate::{mind::ResidentView, society::Order};

#[derive(Clone, Copy, PartialEq)]
enum Mode {
    Off,
    Once,
    Review,
}

fn mode() -> Mode {
    match std::env::var("AIWORLD_ORDERS").as_deref() {
        Ok("single") => Mode::Once,
        Ok("review") => Mode::Review,
        _ => Mode::Off,
    }
}

pub(super) fn enabled() -> bool {
    mode() != Mode::Off
}

pub(crate) fn offer(v: &ResidentView, to: Id) -> Option<(&'static str, Action)> {
    if !enabled() {
        return Some((
            "Поручу знакомому подготовить интервью.",
            Action::Offer {
                to,
                brief: super::super::LEGACY_BRIEF.into(),
                fee: 250,
                days: 10,
            },
        ));
    }
    let p = v.society.strategy.as_ref()?;
    let request = Request::wanted(p, SimTime::parse(&v.date)?)?;
    Some((
        match request.metric {
            Metric::Skill => "Хочу учиться на практике. Узнаю, как начать в нашем районе.",
            Metric::Fitness => "Хочу больше двигаться. Выясню, где гуляют соседи.",
            Metric::Friends => "Ищу компанию. Спрошу соседей, как у них завязывается разговор.",
            Metric::Cash => "Хочу собрать бытовой резерв. Попрошу разбить сумму по неделям.",
        },
        Action::Routine { to, request },
    ))
}

pub(crate) fn respond(v: &ResidentView, o: &Order) -> Option<(String, Action)> {
    decide(v, o, mode())
}

fn decide(v: &ResidentView, o: &Order, mode: Mode) -> Option<(String, Action)> {
    use Action::*;
    let d = &o.deal;
    let req = d.routine?;
    let deal = d.id;
    let buyer = d.buyer == v.id;
    let cancel = |why: &str| Some((why.to_string(), Cancel { deal }));
    if !buyer && d.worker != v.id {
        return None;
    }
    if o.late {
        return cancel("Срок этапа истёк. Закрою заказ без оплаты.");
    }
    // During an agreed working period only the worker can withdraw.
    // Don't keep proposing an illegal buyer cancellation on every wake.
    if buyer
        && d.phase != Phase::Working
        && !req.relevant(v.society.strategy.as_ref(), SimTime::parse(&v.date)?)
    {
        return cancel("Для этой цели работа уже не пригодится.");
    }
    let price = d.terms().fee;
    match d.phase {
        Phase::Offered if d.terms().author != v.id => {
            if buyer && (price > MAX_FEE || v.cash_uah < 1000.) {
                return cancel("Не могу выделить столько на заказ.");
            }
            if !buyer {
                if v.energy < 25. {
                    return cancel("Нет сил на дополнительную работу.");
                }
                if price < MAX_FEE && d.history.len() == 1 {
                    return Some((
                        "На подготовку уйдёт час. Предложу свою цену.".into(),
                        Counter {
                            deal,
                            fee: MAX_FEE,
                            days: 12,
                        },
                    ));
                }
            }
            Some(("Цена и срок меня устраивают.".into(), Accept { deal }))
        }
        Phase::Working if !buyer && v.energy >= 25. => {
            let revised = d.feedback.is_some();
            let text = req.draft(revised || v.traits.conscientiousness >= 0.5);
            let reason = if revised {
                "Исправлю замечание по согласованному заданию."
            } else if req.metric == Metric::Cash {
                "Разложу резерв на четыре взноса."
            } else {
                "Подберу вопросы для беседы с новым соседом."
            };
            Some((reason.into(), Deliver { deal, text }))
        }
        Phase::Delivered if buyer => {
            if v.cash_uah < f64::from(price) + 600. {
                return cancel("После оплаты не хватит на ближайшие расходы.");
            }
            match req.inspect(d.result.as_deref().unwrap_or("")) {
                Ok(()) => Some((
                    if req.metric == Metric::Cash {
                        "Сумма и порядок взносов сходятся. Оплачу расчёт."
                    } else {
                        "Все три нужные темы раскрыты. Оплачу вопросы."
                    }
                    .into(),
                    Pay { deal },
                )),
                Err(feedback) if mode == Mode::Review && d.feedback.is_none() => {
                    Some((feedback.clone(), Revise { deal, feedback }))
                }
                Err(reason) => cancel(&reason),
            }
        }
        _ => None,
    }
}
