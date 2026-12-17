//! A deterministic stand-in for a language model, used for tests and for running the engine
//! offline. It reads personality and state and picks plausible things; it is not intelligent.
//! Real models plug into the same `Mind` trait.

use crate::mind::*;
use crate::model::*;
use crate::rng::{Rng, fnv1a};
use anyhow::Result;

pub struct MockMind;

fn has_word(s: &str, w: &str) -> bool {
    s.split(|c: char| !c.is_alphanumeric()).any(|x| x == w)
}

/// (what it is, archetype, typical start capital in UAH)
const IDEAS: [(&str, &str, f64); 7] = [
    ("cafe", "food_venue", 300_000.0),
    ("barbershop", "local_service", 120_000.0),
    ("online souvenir shop", "online_store", 90_000.0),
    ("delivery app", "software_startup", 200_000.0),
    ("tutoring center", "education", 150_000.0),
    ("video studio", "creative_studio", 180_000.0),
    ("consulting practice", "consulting", 40_000.0),
];

const TOPICS: [&str; 6] = ["daily life", "fitness", "food", "the city", "work", "humor"];

/// Offline demonstration uses the same invitations, limits and effort as model decisions.
fn shared_step(v: &ResidentView, reason: WakeReason, rng: &mut Rng) -> Option<ReflectResponse> {
    use crate::projects::Status;
    let answer = |wish: &str, action| {
        Some(ReflectResponse {
            lookup: None,
            thought: wish.into(),
            intents: vec![wish.into()],
            actions: vec![vec![action]],
        })
    };
    if !matches!(reason, WakeReason::Weekly | WakeReason::Message) {
        return None;
    }
    if let Some(p) = v
        .projects
        .iter()
        .find(|p| p.status == Status::Invited && p.team[1] == v.id)
    {
        let accept = v.energy >= 25.0 && v.cash_uah >= 0.0 && rng.chance(0.75);
        return answer(
            if accept {
                "Хочу поработать вместе."
            } else {
                "Сейчас не возьмусь за новый проект."
            },
            Primitive::ProjectReply { project: p.id, accept },
        );
    }
    if reason != WakeReason::Weekly || v.cash_uah < 0.0 || v.energy < 32.0 {
        return None;
    }
    for p in &v.projects {
        let side = p.side(v.id)?;
        if p.status != Status::Active || p.effort[side] >= 120 {
            continue;
        }
        let entry=match (p.title.as_str(),side){
            ("Голоса района",0)=>"Начнём у ближайшей остановки. Спросим прохожих, где они впервые почувствовали себя здесь дома.".into(),
            ("Голоса района",_)=>"Запишем ответы на телефон с разрешения собеседников. Перед публикацией каждый сможет прослушать и удалить свою запись.".into(),
            ("Киноклуб по пятницам",0)=>"Пробный показ для восьми человек. Выберем короткометражку со свободной лицензией и оставим полчаса на разговор.".into(),
            ("Киноклуб по пятницам",_)=>"Каждый зритель приносит вопрос о фильме. В конце голосуем за тему следующего показа и выбираем ведущего.".into(),
            (_,0)=>format!("Моя часть «{}» — описание задачи и два варианта решения для жителей {}. Сравним стоимость и доступность.",p.title,v.city),
            (_,_)=>format!("Предлагаю небольшое испытание «{}» среди знакомых. Запишем, что оказалось полезным, а что нужно изменить.",p.title),
        };
        return answer(
            "Пора закончить свою часть общего черновика.",
            Primitive::Contribute {
                project: p.id,
                entry,
                minutes: 120 - p.effort[side],
            },
        );
    }
    if !v.projects.is_empty() || !rng.chance(0.035) {
        return None;
    }
    let peer = v.people.iter().find(|p| p.age >= 14 && p.closeness >= 0.25)?;
    if rng.chance(0.75) {
        if let crate::initiatives::Action::Propose {title,need,method,..} =
            crate::initiatives::concept(v,rng) {
            let brief=format!("{} · {}",need,method).chars().take(220).collect();
            return answer("Предложу совместный черновик.",
                Primitive::Collaborate { with:peer.id,title,brief });
        }
    }
    let (title, brief) = if rng.chance(0.5) {
        (
            "Киноклуб по пятницам",
            "Составим программу первого вечера и правила обсуждения.",
        )
    } else {
        ("Голоса района", "Придумаем, как собрать аудиоистории наших соседей.")
    };
    answer(
        "Хочу предложить знакомому общее дело.",
        Primitive::Collaborate {
            with: peer.id,
            title: title.into(),
            brief: brief.into(),
        },
    )
}

/// Offline residents see the same limited information as a model. Only handle
/// briefs we can actually write, and never agree to arbitrary counter-prices.
fn society_step(v: &ResidentView, reason: WakeReason, rng: &mut Rng) -> Option<ReflectResponse> {
    use crate::society::{Action::*, Metric, Outcome, Phase};
    if !matches!(reason, WakeReason::Weekly | WakeReason::Message) {
        return None;
    }
    let step = |wish: &str, p| {
        Some(ReflectResponse {
            lookup: None,
            thought: wish.into(),
            intents: vec![wish.into()],
            actions: vec![vec![p]],
        })
    };
    let act = |wish: &str, action| step(wish, Primitive::Society { action });
    let s = &v.society;
    const BRIEF: &str = "Составить три вопроса для интервью с новым жителем района.";
    for o in &s.orders {
        let d = &o.deal;
        let deal = d.id;
        match d.phase {
            Phase::Offered if d.terms().author != v.id => {
                if d.brief != BRIEF
                    || (d.buyer == v.id && (d.terms().fee > 350 || v.cash_uah < 1000.))
                {
                    return act("Сейчас не смогу взяться за этот заказ.", Cancel { deal });
                }
                if d.worker == v.id && d.terms().fee < 300 && d.history.len() == 1 {
                    return act(
                        "На подготовку уйдёт час. Предложу свою цену.",
                        Counter {
                            deal,
                            fee: 300,
                            days: 12,
                        },
                    );
                }
                return act("Цена и срок меня устраивают.", Accept { deal });
            }
            Phase::Working if d.worker == v.id && d.brief == BRIEF && v.energy >= 25. => {
                let text = if d.feedback.is_some() {
                    "Что удивило вас в первый день? Где вы познакомились с соседями? Куда пригласите друзей в выходные?"
                } else {
                    "Почему вы выбрали наш район? Какое место уже стало любимым? Чего пока не хватает рядом с домом?"
                };
                return act(
                    "Подготовлю вопросы и отправлю заказчику.",
                    Deliver {
                        deal,
                        text: text.into(),
                    },
                );
            }
            Phase::Delivered
                if d.buyer == v.id && d.brief == BRIEF && v.cash_uah >= d.terms().fee as f64 =>
            {
                if d.result
                    .as_ref()
                    .is_some_and(|s| s.matches('?').count() >= 3)
                {
                    return act("Все три вопроса на месте. Оплачу работу.", Pay { deal });
                }
                if d.feedback.is_none() {
                    return act(
                        "Попрошу дополнить список.",
                        Revise {
                            deal,
                            feedback: "Нужны три отдельных вопроса.".into(),
                        },
                    );
                }
            }
            _ => {}
        }
    }
    if reason != WakeReason::Weekly || v.cash_uah < 0. || v.age < 14 {
        return None;
    }
    if let Some(i) = s.invitations.first() {
        let group = i.group;
        if s.councils.len() < 4 && rng.chance(0.75) {
            return step("Мне близка эта цель. Присоединюсь.", Primitive::JoinGroup { group });
        }
        return act("Не готов участвовать.", Decline { group });
    }
    if v.age >= 16 && s.councils.is_empty() && rng.chance(0.018)
        && v.people.iter().any(|p| p.closeness >= 0.15 && p.age >= 14) {
        return act("Хочу собрать соседей для взаимопомощи.", Found {
            name: format!("Соседский круг №{}", v.id),
            mission: "Организуем обмен книгами и вещами, помогаем новым соседям обжиться.".into(),
        });
    }
    for c in &s.councils {
        let group = c.group;
        if c.mission.is_some() && c.chair == v.id && c.members < 4 && rng.chance(if c.members == 1 {0.5} else {0.1}) {
            if let Some(p) = v.people.iter().find(|p| p.age >= 14 && p.closeness >= 0.15 && !c.team.contains(&p.id)) {
                return act("Приглашу знакомого в наше объединение.", Invite { group, to: p.id });
            }
        }
        if c.can_vote {
            return act(
                "Решу, поддерживать ли обращение клуба.",
                Vote {
                    group,
                    yes: rng.chance(0.55 + 0.4 * v.traits.agreeableness as f64),
                },
            );
        }
        if c.outcome == Some(Outcome::Approved) {
            return act(
                "Большинство за. Опубликую согласованный текст.",
                Publish { group },
            );
        }
        if c.members >= 2
            && matches!(c.outcome, None | Some(Outcome::Expired | Outcome::Rejected))
            && rng.chance(0.24)
        {
            return act("Вынесу на голосование приглашение для новичков.",Motion{group,text:"В субботу проведём открытую встречу. Напишите нам, если хотите присоединиться или предложить тему для разговора.".into()});
        }
    }
    if v.age >= 18 && s.orders.is_empty() && v.cash_uah > 1500. && rng.chance(0.04) {
        if let Some(p) = v.people.iter().find(|p| p.closeness >= 0.15 && p.age >= 18) {
            return act(
                "Поручу знакомому подготовить интервью.",
                Offer {
                    to: p.id,
                    brief: BRIEF.into(),
                    fee: 250,
                    days: 10,
                },
            );
        }
    }
    if rng.chance(0.09) {
        if let Some(r) = s
            .reports
            .iter()
            .find(|r| r.path.len() > 1 && v.nearby.iter().any(|n| n.id == r.person))
        {
            return act(
                "Слышал это от других. Лучше уточнить лично.",
                Check { person: r.person },
            );
        }
        for r in s
            .reports
            .iter()
            .filter(|r| r.confidence >= 35 && r.path.len() < 4)
        {
            if let Some(p) = v
                .people
                .iter()
                .find(|p| p.closeness >= 0.15 && !r.path.contains(&p.id) && p.id != r.person)
            {
                return act(
                    "Поделюсь новостями о знакомом.",
                    Share {
                        person: r.person,
                        to: p.id,
                    },
                );
            }
        }
        if let Some(n) = v.nearby.first() {
            return act("Узнаю, чем сейчас занят сосед.", Check { person: n.id });
        }
    }
    if let Some(p) = &s.strategy {
        if !p.overdue && p.current < p.plan.target {
            let behind = p.current < p.expected;
            if v.energy > 35. && rng.chance(if behind { 0.23 } else { 0.045 }) {
                let activity = match p.plan.metric {
                    Metric::Cash if v.job.is_some() => Activity::WorkExtra,
                    Metric::Cash => Activity::JobSearch,
                    Metric::Skill => Activity::Study,
                    Metric::Fitness => Activity::Exercise,
                    Metric::Friends => {
                        let n = v.nearby.iter().find(|p| p.closeness < 0.4)?;
                        return step(
                            "Хочу лучше узнать соседей.",
                            Primitive::Say {
                                to: n.id,
                                text: "Как вы обычно проводите выходные?".into(),
                            },
                        );
                    }
                };
                let wish = if behind {
                    "Отстаю от плана, выделю больше времени."
                } else {
                    "Продолжу двигаться к цели."
                };
                return step(
                    wish,
                    Primitive::SpendTime {
                        activity,
                        minutes: if behind { 120 } else { 60 },
                    },
                );
            }
            return None;
        }
    }
    if rng.chance(if s.strategy.is_none() { 0.1 } else { 0.3 }) {
        let (metric, goal, target) = if v.traits.openness > 0.55 && v.skill < 90. {
            (
                Metric::Skill,
                "Поднять квалификацию для смены работы",
                v.skill as i64 + 6,
            )
        } else if v.fitness < 50. && v.traits.conscientiousness > 0.5 {
            (
                Metric::Fitness,
                "Вернуться в форму к следующему сезону",
                v.fitness as i64 + 8,
            )
        } else {
            (
                Metric::Cash,
                "Создать запас на случай потери работы",
                v.cash_uah as i64 + 5000,
            )
        };
        return act(
            "Определю приоритет на полгода.",
            Strategy {
                goal: goal.into(),
                metric,
                target,
                days: 180,
            },
        );
    }
    None
}

impl Mind for MockMind {
    fn name(&self) -> &str {
        "mock-v1"
    }

    fn cacheable(&self) -> bool {
        false
    }

    fn reflect(&self, req: &ReflectRequest) -> Result<ReflectResponse> {
        let v = &req.view;
        let h = fnv1a(serde_json::to_string(req).unwrap().as_bytes());
        let mut rng = Rng::keyed(h, &[1]);

        if let Some(step) = shared_step(v, req.reason, &mut rng) {
            return Ok(step);
        }
        if req.reason == WakeReason::Weekly {
            if let Some(step) = crate::initiatives::offline(v, &mut Rng::keyed(h, &[0x1dea])) {
                return Ok(step);
            }
        }
        if crate::society::evenings_enabled()
            && let Some(step) = crate::society::evening_step(v, req.reason, Rng::keyed(h, &[0xE20])) {
            return Ok(step);
        }
        if let Some(step) = society_step(v, req.reason, &mut Rng::keyed(h, &[2])) {
            return Ok(step);
        }
        if req.reason == WakeReason::Deadline {
            let mut intents = Vec::new();
            let mut actions = Vec::new();
            for plan in v.plans.iter().filter(|p| p.date <= v.date).take(3) {
                intents.push(plan.goal.clone());
                let mut step = Vec::new();
                let mut next = None;
                let update = if plan.goal == "Вернуться к занятиям" && plan.to.is_none() {
                    if v.energy < 25.0 && plan.steps < 2 {
                        next = Some("Повторить материал после отдыха".into());
                        "Сначала восстановлю силы"
                    } else {
                        step.push(Primitive::SpendTime {
                            activity: Activity::Study,
                            minutes: 45,
                        });
                        "Выделяю время на занятие"
                    }
                } else if plan.steps == 0 {
                    next = Some(plan.next.clone());
                    "Пока нет подтверждения результата, нужно ещё время"
                } else {
                    "Пока не могу подтвердить результат"
                };
                step.push(Primitive::Review {
                    id: plan.id,
                    update: update.into(),
                    next,
                    days: 3,
                });
                actions.push(step);
            }
            return Ok(ReflectResponse {
                lookup: None,
                thought: "Пора свериться с планами и обещаниями.".into(),
                intents,
                actions,
            });
        }

        // Someone wrote: answer questions, and now and then an ordinary note; conversations end.
        let mut intents: Vec<String> = Vec::new();
        for m in v.inbox.iter().rev().take(2) {
            if (m.text.contains('?') || rng.chance(0.2)) && !intents.iter().any(|i| i.ends_with(&m.from)) {
                intents.push(format!("reply to {}", m.from));
            }
        }
        if req.reason == WakeReason::Message {
            return Ok(ReflectResponse {
                lookup: None,
                thought: format!(
                    "{} wrote to me; I should answer.",
                    v.inbox.last().map(|m| m.from.as_str()).unwrap_or("someone")
                ),
                intents,
                actions: vec![],
            });
        }

        if req.reason == WakeReason::Distress || v.cash_uah < 0.0 {
            if let Some(o) = v.openings.first() {
                intents.push(format!("apply to {}", o.name));
            }
            intents.push("look for a better paid job".to_string());
            if v.job.is_some() {
                intents.push("pick up extra work".to_string());
            }
            intents.truncate(3);
            return Ok(ReflectResponse {
                lookup: None,
                thought: format!("Money is tight: {:.0} UAH. Something has to change.", v.cash_uah),
                intents,
                actions: vec![],
            });
        }

        let t = &v.traits;
        let has = |s: &str| v.owns.iter().any(|o| o == s);
        let mut c: Vec<(String, f64)> = Vec::new();

        if has("gym_membership_month") {
            c.push(("go work out".into(), 1.0 + 1.5 * t.conscientiousness as f64));
        } else {
            c.push((
                "get a gym membership".into(),
                0.3 + 1.5 * t.conscientiousness as f64 + if v.fitness < 40.0 { 1.0 } else { 0.0 },
            ));
        }
        c.push(("get a haircut".into(), 0.3 + (60.0 - v.appearance as f64).max(0.0) / 25.0));
        c.push(("study something new".into(), 0.3 + t.openness as f64));
        c.push(("rest and sleep".into(), 0.3 + (60.0 - v.energy as f64).max(0.0) / 20.0));
        c.push((format!("post on social media about {}", TOPICS[rng.range(0, TOPICS.len() as i64) as usize]), 0.15 + 1.1 * t.extraversion as f64 + 0.5 * t.openness as f64));
        let mut proposed = false;
        if !v.nearby.is_empty() {
            let n = rng.pick(&v.nearby).clone();
            c.push((format!("meet {}", n.name), 0.4 + 2.0 * t.extraversion as f64));
            c.push((format!("message {}", n.name), 0.2 + 1.2 * t.extraversion as f64));
            if v.following < 6 {
                c.push((format!("follow {}", n.name), 0.15 + 0.4 * t.extraversion as f64));
            }
            let single = v.age >= 18 && (v.relationship.starts_with("Single") || v.relationship.starts_with("Divorced") || v.relationship.starts_with("Widowed"));
            if single && n.closeness > 0.1 && v.relationships.as_ref().is_none_or(|ids|ids.contains(&n.id)) {
                proposed = true;
                let target = if v.relationships.is_some() { format!("#{}", n.id) } else { n.name.clone() };
                c.push((format!("ask {} out", target), 0.1 + 1.6 * n.closeness as f64 + 0.2 * t.extraversion as f64));
            }
            if v.cash_uah > 3000.0 && t.agreeableness > 0.55 {
                c.push((format!("help {} with money", n.name), 0.4));
            }
        }
        if req.reason == WakeReason::Weekly {
            crate::relationships::add_options(v, proposed, &mut c);
        }
        let deposit = v.bank.iter().find_map(|l| l.strip_prefix("Deposit: ")).and_then(|r| r.split(' ').next()).and_then(|n| n.parse::<f64>().ok()).unwrap_or(0.0);
        let has_loans = v.bank.iter().any(|l| l.starts_with("Loan #"));
        let owns_flat = v.bank.iter().any(|l| l.starts_with("Owns the flat"));
        if v.age >= 18 && v.cash_uah > 80_000.0 && t.conscientiousness > 0.4 {
            c.push(("put savings on a bank deposit".into(), 0.1 + 0.3 * t.conscientiousness as f64));
        }
        if deposit > 0.0 && v.cash_uah < 3000.0 {
            c.push(("take money from the deposit".into(), 1.2));
        }
        if v.age >= 21 && v.job.is_some() && v.cash_uah < 6000.0 && !has_loans && v.options.as_ref().is_none_or(|o| o.can_borrow_30k) {
            c.push(("take a bank loan".into(), 0.12 + 0.2 * (1.0 - t.conscientiousness as f64)));
        }
        if has_loans && v.cash_uah > 60_000.0 {
            c.push(("repay my loans".into(), 0.4));
        }
        if v.age >= 25 && !owns_flat && v.cash_uah > 300_000.0 && v.job.is_some() && v.options.as_ref().is_none_or(|o| o.can_buy_home) {
            c.push(("buy a flat of my own".into(), 0.15 + 0.2 * t.conscientiousness as f64));
        }
        let studying = v.career.iter().any(|l| l.starts_with("Studying"));
        if v.age >= 17 && v.age <= 40 && !studying && v.cash_uah > 15_000.0 && t.openness > 0.45 {
            c.push(("enroll in a course".into(), 0.1 + 0.4 * t.openness as f64));
            if v.cash_uah > 40_000.0 && v.age <= 30 {
                c.push(("enroll in university".into(), 0.08));
            }
        }
        if v.age >= 14 && v.groups.iter().any(|g| g.starts_with("Open group")) && t.extraversion > 0.35 {
            c.push(("join a local group".into(), 0.1 + 0.3 * t.extraversion as f64));
        }
        if v.age >= 16 && !v.groups.iter().any(|g| g.starts_with("Member of")) && t.extraversion > 0.45 && t.openness > 0.4 {
            c.push(("start a hobby club".into(), 0.05 + 0.1 * t.extraversion as f64));
        }
        let making = v.works.iter().any(|w| w.starts_with("In the making"));
        if v.age >= 16 && !making && t.openness > 0.5 {
            c.push(("write a song".into(), 0.06 + 0.2 * t.openness as f64));
            if t.conscientiousness > 0.5 {
                c.push(("write a book".into(), 0.05 + 0.1 * t.conscientiousness as f64));
            }
        }
        if v.nearby.len() >= 3 && v.cash_uah > 8000.0 && t.extraversion > 0.4 {
            c.push(("host a party".into(), 0.1 + 0.5 * t.extraversion as f64));
        }
        if let Some(n) = v.nearby.first() {
            if v.cash_uah > 3000.0 && n.closeness > 0.2 && t.agreeableness > 0.4 {
                c.push((format!("give {} a present", n.name), 0.15 + 0.3 * t.agreeableness as f64));
            }
        }
        if let Some(l) = v.market.first() {
            if v.cash_uah > 150_000.0 && !l.contains("free float 0.0%") {
                c.push(("buy shares on the exchange".into(), 0.12 + 0.2 * t.openness as f64));
            }
        }
        if v.cash_uah < 3000.0 && v.market.iter().any(|l| l.contains("you hold")) {
            c.push(("sell some shares".into(), 1.0));
        }
        if let Some(b) = &v.my_business {
            if v.cash_uah > 0.0 && b.profit_last_uah > 5000.0 {
                c.push(("take my company public".into(), 0.06));
            }
        }
        if v.age >= 18 && v.cash_uah < 6000.0 && t.agreeableness < 0.5 && t.conscientiousness < 0.55 {
            c.push(("steal something to get by".into(), 0.05 + 0.4 * (0.5 - t.agreeableness as f64).max(0.0)));
        }
        if !v.health_lines.is_empty() && v.health_lines.iter().any(|l| l.contains("not treated")) {
            c.push(("see a doctor".into(), 1.5 + 2.0 * (60.0 - v.health as f64).max(0.0) / 60.0));
        }
        if v.age >= 22 && v.age <= 40 && (v.relationship.starts_with("In a relationship") || v.relationship.starts_with("Married")) {
            c.push(("plan to have a baby".into(), 0.12 + 0.2 * t.agreeableness as f64));
            c.push(("hold off on having children".into(), 0.05 + 0.1 * t.openness as f64));
        }
        if v.job.is_some() && v.mood > 45.0 && v.options.as_ref().is_none_or(|o| o.can_ask_raise) {
            c.push(("ask my boss for a raise".into(), 0.12 + 0.25 * t.conscientiousness as f64));
        }
        if v.job.is_some() && v.mood < 35.0 {
            c.push(("quit my job".into(), 0.05 + 0.1 * t.neuroticism as f64));
        } else if v.job.is_some() {
            // Turnover in Kyiv in 2019 was about a third of staff a year (Ukrstat), mostly by choice:
            // some leave for something better, or for nothing yet, without being miserable.
            c.push(("quit my job".into(), 0.006 + 0.012 * t.openness as f64));
        }
        if v.relationship.starts_with("In a relationship") {
            c.push(("propose to my partner".into(), 0.12 + 0.3 * t.agreeableness as f64));
            c.push(("break up with my partner".into(), 0.03 + 0.12 * t.neuroticism as f64));
        }
        c.push((
            "buy a new smartphone".into(),
            if has("smartphone") { 0.02 } else { 0.1 + if v.cash_uah > 20_000.0 { 0.1 } else { 0.0 } },
        ));
        if v.cash_uah > 100_000.0 && v.appearance < 45.0 {
            c.push(("get a nose job (rhinoplasty)".into(), 0.1 + 0.3 * t.openness as f64));
        }
        let cars: Vec<u32> = v.assets.iter().filter_map(|l| l.strip_prefix("Car #")).filter_map(|r| r.split(':').next()?.parse().ok()).collect();
        let props: Vec<(u32, bool, bool)> = v.assets.iter().filter_map(|l| {
            let id = l.strip_prefix("Property #")?.split(':').next()?.parse().ok()?;
            Some((id, l.contains("not let"), l.contains("flat in")))
        }).collect();
        if v.age >= 21 && v.job.is_some() && cars.is_empty() && v.cash_uah > 100_000.0 {
            c.push(("buy a used car".into(), 0.008 + 0.012 * (v.cash_uah / 600_000.0).min(1.0)));
        }
        if v.age >= 25 && v.cash_uah > 1_200_000.0 && cars.len() < 2 && t.openness > 0.4 {
            c.push(("buy a new car".into(), 0.005 + 0.01 * t.extraversion as f64));
        }
        if !cars.is_empty() && v.cash_uah < 2_000.0 && v.cash_uah > -1e9 {
            c.push(("sell my car".into(), 0.2));
        }
        if v.age >= 28 && owns_flat && v.cash_uah > 550_000.0 && props.len() < 3 && t.conscientiousness > 0.4 {
            c.push(("buy another flat to rent out".into(), 0.02 + 0.03 * t.conscientiousness as f64));
        }
        if v.age >= 35 && v.cash_uah > 700_000.0 && props.len() < 3 && t.openness > 0.45 {
            c.push(("buy a country cottage".into(), 0.012 + 0.02 * t.openness as f64));
        }
        if props.iter().any(|(_, free, flat)| *free && *flat) {
            c.push(("rent out my spare flat".into(), 0.6));
        }
        if !props.is_empty() && v.cash_uah < 0.0 {
            c.push(("sell my property to cover debts".into(), 0.5));
        }

        // Work and business.
        match &v.my_business {
            None => {
                if v.cash_uah > 60_000.0 && t.openness > 0.4 && v.age < 65 {
                    let (idea, _, _) = IDEAS[rng.range(0, IDEAS.len() as i64) as usize];
                    let boost = if v.job.as_deref() == Some("entrepreneur") { 0.5 } else { 0.0 };
                    c.push((format!("start a {idea} business called {} {}", v.name.split(' ').next_back().unwrap_or("Local"), idea.split(' ').next_back().unwrap_or("Co")), 0.1 + boost + 0.3 * t.openness as f64));
                }
            }
            Some(b) => {
                if (b.employees as u32) < b.target_staff && b.cash_uah > 60_000.0 && !v.nearby.is_empty() {
                    let n = rng.pick(&v.nearby).clone();
                    c.push((format!("hire {} for my business", n.name), 0.5));
                }
                if !b.products.is_empty() {
                    c.push(("advertise my business".into(), 0.2));
                }
                if b.products.len() < 6 {
                    let urgency = match b.products.len() { 0 => 5.0, 1 => 2.0, _ => 0.8 };
                    c.push(("add a new product to my business".into(), urgency));
                }
                if !b.products.is_empty() {
                    c.push(("change prices at my business".into(), 0.2));
                }
                if !b.seeking_funding && b.cash_uah < 50_000.0 {
                    c.push(("ask investors for funding".into(), 0.4));
                }
            }
        }
        if v.cash_uah > 200_000.0 {
            if let Some(f) = v.funding_asks.first() {
                c.push((format!("invest in {}", f.name), 0.5));
            }
        }
        if let Some(o) = v.openings.first() {
            if v.job.is_none() || v.job.as_deref() == Some("unemployed") {
                c.push((format!("apply to {}", o.name), 1.5));
            } else {
                c.push((format!("apply to {}", o.name), 0.1));
            }
        }

        // A decided move is carried through: the world works out the next step, the person takes it.
        if let Some(p) = &v.move_plan {
            if p.action.is_some() {
                c.push(("follow my move plan".into(), 3.0));
            }
        } else if !v.destinations.is_empty() && v.age >= 20 && v.age <= 50 {
            let d = rng.pick(&v.destinations).clone();
            c.push((format!("decide to move to {}", d.name), 0.02 + 0.07 * t.openness as f64 * (v.skill as f64 / 100.0 + 0.3)));
        }

        // Looking beyond Kyiv: rare, and only for the curious.
        if !v.destinations.is_empty() {
            let d = rng.pick(&v.destinations).clone();
            let curious = t.openness as f64;
            let has_permit = d.entry == "permit";
            let has_offer = d.has_offer;
            if matches!(d.entry.as_str(), "citizen" | "permit" | "visitor") && v.cash_uah > 40_000.0 {
                c.push((format!("travel to {} for a week", d.name), 0.06 + 0.35 * curious));
            }
            let researched = crate::legal::researched(&v.knowledge, &d.country);
            if !researched {
                c.push((format!("research moving to {}", d.country), 0.04 + 0.2 * curious));
            }
            if !has_offer && curious > 0.5 && v.skill > 35.0 {
                c.push((format!("look for a job in {}", d.country), 0.06 + 0.1 * curious));
            }
            if v.languages.iter().find(|(l, _)| *l == d.language).map(|(_, x)| *x).unwrap_or(0.0) < 0.6 {
                c.push((format!("learn the language {}", d.language), 0.05 + 0.15 * curious));
            }
            if d.entry == "need_visa" && v.cash_uah > 10_000.0 && researched {
                c.push((format!("apply for a visa to {}", d.country), 0.12));
            }
            if let Some(route) = d.eligible_routes.first() {
                if has_offer || v.cash_uah > 150_000.0 {
                    c.push((format!("apply for residence {route}"), 0.2));
                }
            }
            if d.can_relocate && d.entry != "citizen" && (has_offer || has_permit || curious > 0.75) && v.cash_uah > 60_000.0 {
                c.push((format!("move to {}", d.name), 0.1 + if has_offer || has_permit { 0.4 } else { 0.0 }));
            }
            if has_permit {
                c.push((format!("apply for citizenship of {}", d.country), 0.15));
            }
        }

        // Keep habits possible but let past choices matter. Protect recovery and
        // scheduled commitments from the novelty preference.
        for (wish, weight) in &mut c {
            if matches!(wish.as_str(), "rest and sleep" | "see a doctor" | "follow my move plan" | "repay my loans") {
                continue;
            }
            let marker = format!("I wanted to '{wish}' ->");
            if v.diary.iter().rev().take(4).any(|line| line.contains(&marker)) {
                *weight *= 0.35;
            }
        }
        let room = 3usize.saturating_sub(intents.len()).min(2);
        for _ in 0..room.max(if intents.is_empty() { 2 } else { 0 }) {
            if c.is_empty() {
                break;
            }
            let w: Vec<f64> = c.iter().map(|x| x.1).collect();
            let i = rng.weighted(&w);
            intents.push(c.remove(i).0);
        }
        if v.plans.is_empty() && intents.iter().any(|i| i == "study something new") && rng.chance(0.4) {
            let actions = intents
                .iter()
                .map(|i| {
                    if i == "study something new" {
                        vec![
                            Primitive::SpendTime {
                                activity: Activity::Study,
                                minutes: 60,
                            },
                            Primitive::Plan {
                                goal: "Вернуться к занятиям".into(),
                                next: "Повторить материал".into(),
                                days: 4,
                                to: None,
                            },
                        ]
                    } else {
                        vec![]
                    }
                })
                .collect();
            return Ok(ReflectResponse {
                lookup: None,
                thought: "Хочу закрепить то, что сейчас изучаю.".into(),
                intents,
                actions,
            });
        }
        Ok(ReflectResponse {
            lookup: None,
            thought: format!("This week I want to {}.", intents.join(" and ")),
            intents,
            actions: vec![],
        })
    }

    fn decompose(&self, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        Ok(self.decompose_inner(req))
    }

    fn social(&self, req: &SocialRequest) -> Result<f64> {
        let c = req.view.nearby.iter().find(|n| n.id == req.to).map(|n| n.closeness as f64).unwrap_or(0.0);
        Ok((0.55 + 0.35 * c + 0.15 * (req.view.traits.agreeableness as f64 - 0.5)).clamp(0.05, 0.98))
    }

    fn assess_business(&self, req: &BusinessRequest) -> Result<f64> {
        // A stand-in opinion: some ideas are simply better than others, and skill helps.
        let h = fnv1a(req.pitch.as_bytes()) ^ fnv1a(req.name.as_bytes());
        let luck = (h % 1000) as f64 / 1000.0;
        Ok((0.25 + 0.4 * luck + 0.3 * req.view.skill as f64 / 100.0).clamp(0.05, 0.95))
    }
}

impl MockMind {
    fn decompose_inner(&self, req: &DecomposeRequest) -> Vec<Primitive> {
        let s = req.intent.to_lowercase();
        let v = &req.view;
        let person = |name_hint: &str| -> Option<(ResidentId, String)> {
            v.nearby
                .iter()
                .map(|n| (n.id, n.name.clone()))
                .chain(v.inbox.iter().map(|m| (m.from_id, m.from.clone())))
                .find(|(_, n)| name_hint.contains(&n.to_lowercase()))
        };
        let buy = |category: &str, tier: Tier| Primitive::Buy { category: category.to_string(), tier, seller: None };

        if let Some(activity) = &v.shared_activity {
            if req.intent == activity.intent() { return vec![activity.action()]; }
        }
        if s == "follow my move plan" {
            return v.move_plan.as_ref().and_then(|p| p.action.clone()).into_iter().collect();
        }
        // Borders and moving abroad.
        let dest_by_name = |text: &str| v.destinations.iter().find(|d| text.contains(&d.name.to_lowercase()));
        if let Some(rest) = s.strip_prefix("decide to move to ") {
            return match dest_by_name(rest) {
                Some(d) => vec![Primitive::PlanMove { city: d.city.clone() }],
                None => vec![],
            };
        }
        if let Some(rest) = s.strip_prefix("travel to ") {
            return match dest_by_name(rest) {
                Some(d) => vec![Primitive::Travel { city: d.city.clone(), days: 7 }],
                None => vec![],
            };
        }
        if let Some(rest) = s.strip_prefix("research moving to ") {
            return vec![Primitive::Research { country: rest.trim().to_uppercase() }];
        }
        if let Some(rest) = s.strip_prefix("look for a job in ") {
            return vec![Primitive::SeekForeignJob { country: rest.trim().to_uppercase() }];
        }
        if let Some(rest) = s.strip_prefix("learn the language ") {
            return vec![Primitive::StudyLanguage { language: rest.trim().to_string(), minutes: 120 }];
        }
        if let Some(rest) = s.strip_prefix("apply for a visa to ") {
            return vec![Primitive::ApplyVisa { country: rest.trim().to_uppercase() }];
        }
        if let Some(rest) = s.strip_prefix("apply for residence ") {
            return vec![Primitive::ApplyResidence { path: rest.trim().to_string() }];
        }
        if let Some(rest) = s.strip_prefix("apply for citizenship of ") {
            return vec![Primitive::ApplyCitizenship { country: rest.trim().to_uppercase() }];
        }
        if let Some(rest) = s.strip_prefix("move to ") {
            return match dest_by_name(rest) {
                Some(d) => vec![Primitive::Relocate { city: d.city.clone() }],
                None => vec![],
            };
        }

        // Messaging and social media.
        if s.starts_with("reply to ") || s.starts_with("message ") {
            if let Some((id, name)) = person(&s) {
                let incoming = v.inbox.iter().rev().find(|m| m.from_id == id);
                let text = match incoming {
                    Some(m) if m.text.contains('?') => {
                        let msg = m.text.to_lowercase();
                        if ["деньг", "одолж", "занять", "money", "lend"].iter().any(|q| msg.contains(q)) {
                            "Не хочу ничего обещать, пока не разберусь со своими расходами.".into()
                        } else if v.energy < 35.0 {
                            "Сейчас совсем нет сил обсуждать это. Дай мне немного времени.".into()
                        } else if ["кофе", "встрет", "увид", "coffee", "meet"].iter().any(|q| msg.contains(q)) {
                            if v.nearby.iter().any(|n| n.id == id) {
                                "Давай сначала прогуляемся по району. В выходные тебе удобно?".into()
                            } else {
                                "Давай пока здесь спишемся. Пока не знаю, получится ли приехать.".into()
                            }
                        } else {
                            if v.job.is_some() && v.energy < 55. {
                                "Работа отнимает много сил. Стараюсь оставлять вечера свободными.".into()
                            } else if v.mood < 45. {
                                "Неделя выдалась непростой, пока прихожу в себя.".into()
                            } else {
                                format!("{name}, давай обсудим это при встрече, если будет время.")
                            }
                        }
                    }
                    Some(_) => format!("Спасибо за сообщение, {name}. Радуюсь, когда ты пишешь."),
                    None if v.energy < 40. => format!("{name}, как ты отдыхаешь после долгого дня?"),
                    None => format!("{name}, привет! Что у тебя интересного за неделю?"),
                };
                return vec![Primitive::Message { to: id, text }];
            }
            return vec![];
        }
        if s.starts_with("post on social media") {
            let topic = s.rsplit("about ").next().unwrap_or("daily life").trim().to_string();
            let city = v.city.replace('_', " ");
            let text = match topic.as_str() {
                "fitness" if v.energy < 40.0 => "Когда сил мало, даже прогулка вокруг дома считается тренировкой.".into(),
                "fitness" if v.owns.iter().any(|item| item == "gym_membership_month") => "Абонемент есть. Теперь бы найти компанию для тренировок. Кто ходит в зал по утрам?".into(),
                "fitness" => "Хочу двигаться чаще. С чего вам было проще начать, с ходьбы или с зарядки?".into(),
                "food" if v.cash_uah < 3000. => "Что готовите, когда до зарплаты ещё далеко, а бюджет совсем маленький?".into(),
                "food" => format!("Где вкусно поесть в моём районе? {city}, подскажите свои любимые места."),
                "work" if v.job.is_none() => "Если начинать с нуля, какую профессию вы бы сейчас выбрали?".into(),
                "work" => "У кого получается не думать о работе после конца рабочего дня? Поделитесь секретом.".into(),
                "the city" => format!("{city} пешком. Какой маршрут вы показали бы гостям в первую очередь?"),
                "humor" => "Расписание на выходные почти готово. Осталось уговорить себя его соблюдать.".into(),
                _ if v.mood < 45. => "Бывают недели, когда просто хочется тишины. Что помогает вам переключиться?".into(),
                _ => format!("Сегодня есть время пройтись по району. Кто ещё поблизости? #{city}"),
            };
            return vec![Primitive::Post { text, topic }];
        }
        if s.starts_with("join a local group") {
            let id = v.groups.iter().find(|g| g.starts_with("Open group")).and_then(|g| g.split("(id ").nth(1)).and_then(|r| r.split(',').next()).and_then(|n| n.trim().parse::<u32>().ok());
            return id.map(|group| vec![Primitive::JoinGroup { group }]).unwrap_or_default();
        }
        if s.starts_with("start a hobby club") {
            const CLUBS: [(&str, &str); 6] = [("Книжный клуб", "books"), ("Утренние пробежки", "running"), ("Вечер настолок", "games"), ("Завтрак предпринимателей", "startups"), ("Шахматы в парке", "chess"), ("Походы выходного дня", "hiking")];
            let (name, topic) = CLUBS[(v.id as usize) % CLUBS.len()];
            return vec![Primitive::CreateGroup { name: format!("{name} · {}", v.city.replace('_', " ")), topic: topic.into() }];
        }
        if s.starts_with("write a song") {
            return vec![Primitive::CreateWork { work: "song".into(), title: format!("Song of {}", v.name) }];
        }
        if s.starts_with("write a book") {
            return vec![Primitive::CreateWork { work: "book".into(), title: format!("Notes of {}", v.name) }];
        }
        if s.starts_with("host a party") {
            let guests: Vec<u32> = v.nearby.iter().take(8).map(|n| n.id).collect();
            return vec![Primitive::HostEvent { event: "party".into(), guests, budget_uah: (v.cash_uah * 0.08).clamp(1500.0, 20_000.0) }];
        }
        if s.starts_with("give ") && s.ends_with(" a present") {
            if let Some((id, _)) = person(&s) {
                return vec![Primitive::Gift { to: id, category: "flowers_bouquet".into(), tier: Tier::Standard }];
            }
            return vec![];
        }
        if s.starts_with("buy shares on the exchange") {
            if let Some(id) = v.market.first().and_then(|l| l.split("(id ").nth(1)).and_then(|r| r.split(')').next()).and_then(|n| n.trim().parse::<u32>().ok()) {
                return vec![Primitive::BuyShares { business: id, amount_uah: (v.cash_uah * 0.3).floor() }];
            }
            return vec![];
        }
        if s.starts_with("sell some shares") {
            let held = v.market.iter().find(|l| l.contains("you hold"));
            if let Some(l) = held {
                let id = l.split("(id ").nth(1).and_then(|r| r.split(')').next()).and_then(|n| n.trim().parse::<u32>().ok());
                if let Some(business) = id {
                    return vec![Primitive::SellShares { business, shares: 1_000_000 }];
                }
            }
            return vec![];
        }
        if s.starts_with("take my company public") {
            return v.my_business.as_ref().map(|b| vec![Primitive::ListCompany { business: b.id, pct: 20.0 }]).unwrap_or_default();
        }
        if s.starts_with("steal something") {
            return vec![Primitive::Crime { crime: "theft".into(), victim: None }];
        }
        if s.starts_with("see a doctor") {
            return vec![Primitive::SeeDoctor];
        }
        if s.starts_with("plan to have a baby") {
            return vec![Primitive::PlanFamily { want: true }];
        }
        if s.starts_with("hold off on having children") {
            return vec![Primitive::PlanFamily { want: false }];
        }
        if s.starts_with("enroll in a course") {
            return vec![Primitive::Enroll { program: "course".into() }];
        }
        if s.starts_with("enroll in university") {
            return vec![Primitive::Enroll { program: "bachelor".into() }];
        }
        if s.starts_with("ask my boss") {
            return vec![Primitive::AskRaise];
        }
        if s.starts_with("quit my job") {
            return vec![Primitive::Quit];
        }
        if s.starts_with("put savings") {
            return vec![Primitive::Deposit { amount_uah: (v.cash_uah * 0.4).floor() }];
        }
        if s.starts_with("take money from the deposit") {
            return vec![Primitive::Withdraw { amount_uah: 20_000.0 }];
        }
        if s.starts_with("take a bank loan") {
            return vec![Primitive::Borrow { amount_uah: 30_000.0, months: 12, purpose: "living costs".into() }];
        }
        if s.starts_with("repay my loans") {
            return vec![Primitive::Repay { amount_uah: (v.cash_uah * 0.5).floor() }];
        }
        if s.starts_with("buy a flat") {
            return vec![Primitive::BuyHome { district: v.district.clone() }];
        }
        if s.starts_with("ask ") && s.ends_with(" out") {
            if let Some(ids) = &v.relationships {
                return s.strip_prefix("ask #").and_then(|v|v.strip_suffix(" out"))
                    .and_then(|v|v.parse().ok())
                    .filter(|id| (ids.contains(id) && v.nearby.iter().any(|n| n.id == *id))
                        || v.express_interest.is_some_and(|(who,_)|who == *id))
                    .map(|who| vec![Primitive::Date { who }]).unwrap_or_default();
            }
            if let Some((id, _)) = person(&s) {
                return vec![Primitive::Date { who: id }];
            }
            return vec![];
        }
        if s.starts_with("propose to my partner") {
            let partner = v.relationship.split("(id ").nth(1).and_then(|r| r.split(')').next()).and_then(|n| n.trim().parse::<u32>().ok());
            return partner.map(|who| vec![Primitive::Propose { who }]).unwrap_or_default();
        }
        if s.starts_with("break up") {
            return vec![Primitive::Breakup];
        }
        if s.starts_with("follow ") {
            if let Some((id, _)) = person(&s) {
                return vec![Primitive::Follow { who: id }];
            }
            return vec![];
        }

        // Business.
        if s.starts_with("start a ") && s.contains("business") {
            let (_, archetype, typical) = IDEAS.iter().find(|(idea, _, _)| s.contains(idea)).copied().unwrap_or(("", "other", 150_000.0));
            let name = req.intent.split(" called ").nth(1).unwrap_or("Local Co").trim().to_string();
            let capital = (v.cash_uah * 0.6).min(typical);
            return vec![Primitive::StartBusiness { name, archetype: archetype.to_string(), pitch: req.intent.clone(), capital_uah: capital }];
        }
        if let Some(b) = &v.my_business {
            if s.starts_with("hire ") {
                if let Some((id, _)) = person(&s) {
                    return vec![Primitive::Hire { business: b.id, person: id, wage_uah: b.typical_wage_uah * 1.1 }];
                }
                return vec![];
            }
            if s.starts_with("add a new product") {
                let menu: [&str; 4] = match b.archetype.as_str() {
                    "food_venue" => ["espresso", "croissant", "burger", "restaurant meal"],
                    "retail_shop" | "online_store" => ["LED bulb", "digital thermometer", "wireless headphones", "phone case"],
                    "software_startup" => ["mobile app subscription", "AI model API", "mobile app subscription", "AI model API"],
                    "consulting" | "agency" => ["consulting hour", "consulting hour", "consulting hour", "consulting hour"],
                    _ => ["LED bulb", "notebook", "laptop", "espresso"],
                };
                let start = (fnv1a(format!("{}{}", v.date, b.id).as_bytes()) % 4) as usize;
                let pick = (0..menu.len()).map(|i| menu[(start + i) % menu.len()])
                    .find(|name| !b.products.iter().any(|p| p.name.starts_with(name)))
                    .unwrap_or(menu[start]);
                return vec![Primitive::AddProduct { business: b.id, name: format!("{pick} by {}", b.name), category: pick.to_string(), price_uah: 0.0, quality: 0.5 + (b.reputation as f64 - 50.0) / 200.0 }];
            }
            if s.starts_with("change prices") {
                return match b.products.first() {
                    Some(p) => vec![Primitive::SetPrice { business: b.id, product: p.name.clone(), price_uah: p.price_uah * 1.1 }],
                    None => vec![],
                };
            }
            if s.starts_with("advertise") {
                return vec![Primitive::Advertise { business: b.id, budget_uah: (b.cash_uah * 0.1).clamp(500.0, 20_000.0) }];
            }
            if s.starts_with("ask investors") {
                return vec![Primitive::SeekFunding { business: b.id, amount_uah: 200_000.0, equity_pct: 20.0 }];
            }
        }
        if s.starts_with("apply to ") {
            if let Some(o) = v.openings.iter().find(|o| s.contains(&o.name.to_lowercase())) {
                return vec![Primitive::Apply { business: o.id }];
            }
            return vec![];
        }
        if s.starts_with("invest in ") {
            if let Some(f) = v.funding_asks.iter().find(|f| s.contains(&f.name.to_lowercase())) {
                return vec![Primitive::Invest { business: f.id, amount_uah: (v.cash_uah * 0.25).min(f.ask_uah) }];
            }
            return vec![];
        }

        let named = v.nearby.iter().find(|n| s.contains(&n.name.to_lowercase()));
        if s.contains("help") && s.contains("money") {
            if let Some(n) = named {
                return vec![Primitive::Transfer { to: n.id, amount_minor: 50_000 }];
            }
        }
        if has_word(&s, "meet") {
            if let Some(n) = named {
                return vec![Primitive::Meet { who: n.id, place: "a cafe".into() }];
            }
            return vec![];
        }
        if has_word(&s, "call") || has_word(&s, "talk") {
            if let Some(n) = named {
                return vec![
                    Primitive::Say { to: n.id, text: format!("Hi {}, do you have time to meet this week?", n.name) },
                    Primitive::SpendTime { activity: Activity::Socialize, minutes: 120 },
                ];
            }
            return vec![];
        }
        if s.contains("gym membership") {
            return vec![buy("gym_membership_month", Tier::Standard), Primitive::SpendTime { activity: Activity::Exercise, minutes: 90 }];
        }
        if s.contains("work out") || s.contains("workout") || has_word(&s, "run") {
            return vec![Primitive::SpendTime { activity: Activity::Exercise, minutes: 90 }];
        }
        if s.contains("haircut") {
            return vec![buy("haircut", Tier::Standard)];
        }
        if s.contains("phone") {
            let tier = if v.cash_uah < 15_000.0 {
                Tier::Budget
            } else if v.cash_uah > 150_000.0 {
                Tier::Premium
            } else {
                Tier::Standard
            };
            return vec![buy("smartphone", tier)];
        }
        if s.contains("rhinoplasty") || s.contains("nose job") {
            return vec![buy("plastic_surgery_rhinoplasty", Tier::Standard)];
        }
        if s.starts_with("buy a used car") || s.starts_with("buy a new car") {
            let used = s.contains("used");
            let class = if v.cash_uah > 2_500_000.0 { "premium" } else if v.cash_uah > 900_000.0 { "family" } else if v.cash_uah > 300_000.0 { "compact" } else { "mini" };
            return vec![Primitive::BuyCar { class: class.into(), used }];
        }
        if s.starts_with("sell my car") {
            let id = v.assets.iter().find_map(|l| l.strip_prefix("Car #")?.split(':').next()?.parse().ok());
            return id.map(|id| vec![Primitive::SellCar { id }]).unwrap_or_default();
        }
        if s.starts_with("buy another flat") {
            return vec![Primitive::BuyProperty { what: "flat".into(), district: v.district.clone() }];
        }
        if s.starts_with("buy a country cottage") {
            return vec![Primitive::BuyProperty { what: "dacha".into(), district: v.district.clone() }];
        }
        if s.starts_with("rent out my spare flat") {
            let id = v.assets.iter().find(|l| l.contains("not let") && l.contains("flat in")).and_then(|l| l.strip_prefix("Property #")?.split(':').next()?.parse().ok());
            return id.map(|id| vec![Primitive::RentOut { id }]).unwrap_or_default();
        }
        if s.starts_with("sell my property") {
            let id = v.assets.iter().find_map(|l| l.strip_prefix("Property #")?.split(':').next()?.parse().ok());
            return id.map(|id| vec![Primitive::SellProperty { id }]).unwrap_or_default();
        }
        if has_word(&s, "car") {
            let tier = if v.cash_uah < 300_000.0 { Tier::Budget } else { Tier::Standard };
            return vec![buy("car_used", tier)];
        }
        if s.contains("extra work") {
            return vec![Primitive::SpendTime { activity: Activity::WorkExtra, minutes: 240 }];
        }
        if has_word(&s, "job") {
            return vec![Primitive::SpendTime { activity: Activity::JobSearch, minutes: 180 }];
        }
        if has_word(&s, "study") || has_word(&s, "learn") || has_word(&s, "course") {
            return vec![Primitive::SpendTime { activity: Activity::Study, minutes: 120 }];
        }
        if has_word(&s, "sleep") || has_word(&s, "rest") {
            return vec![Primitive::SpendTime { activity: Activity::Sleep, minutes: 480 }];
        }
        vec![]
    }
}

#[cfg(test)]
mod decision_tests {
    use super::*;

    #[test]
    fn money_question_is_not_automatic_consent() {
        let mut view = sample_view();
        view.inbox[0].text = "Можешь одолжить денег?".into();
        let a = MockMind.decompose(&DecomposeRequest { view, intent: "reply to Ihor Kovalenko".into() }).unwrap();
        assert!(matches!(a.as_slice(), [Primitive::Message { to: 7, text }] if text.contains("расходами")));
    }

    #[test]
    fn city_post_matches_the_resident() {
        let mut view = sample_view();
        view.city = "new_york".into();
        let a = MockMind.decompose(&DecomposeRequest { view, intent: "post on social media about the city".into() }).unwrap();
        assert!(matches!(a.as_slice(), [Primitive::Post { text, .. }] if text.contains("new york") && !text.contains("Kyiv")));
    }
}
