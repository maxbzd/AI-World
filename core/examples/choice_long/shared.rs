//! Shared, pre-existing #9 slot pricing, feature extraction and resolution.
use aiworld_core::{
    events::Event,
    lab,
    life::{self, Choice},
    model::{Primitive, ResolvedAction},
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};

#[derive(Deserialize, Clone)]
pub(super) struct ActivityInfo {
    pub(super) id: String,
    pub(super) minutes: i64,
    pub(super) cost: i64,
    pub(super) learn: bool,
}

// Один раз читаем каталог цен и длительностей из досье нового мира
// (без подписок, до первого хода, в базовых гривнах).
pub(super) fn catalog(w: &World) -> Result<Vec<ActivityInfo>> {
    let menu = life::dossier(w, &w.residents[&1]);
    let mut items: Vec<ActivityInfo> = serde_json::from_value(menu["activities"].clone())?;
    items.retain(|item| {
        matches!(
            Choice {
                activity: item.id.clone(),
                ..Default::default()
            }
            .primitive(),
            Primitive::Leisure { .. }
        )
    });
    Ok(items)
}

#[derive(Debug, PartialEq, Serialize)]
pub(super) struct Context {
    pub(super) relevant_to_skill: bool,
    pub(super) x: [f32; 7],
}

#[derive(Debug, PartialEq, Serialize)]
pub(super) struct Offer {
    pub(super) action: String,
    pub(super) minutes: i64,
    pub(super) price_minor: i64,
    pub(super) x: [f32; 16],
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(super) context: Option<Context>,
}

#[derive(Debug, PartialEq, Serialize)]
pub(super) struct Outcome {
    pub(super) delta: [f64; 3],
    pub(super) declined: bool,
}

// Входы из ResidentView, досье и уже существующей истории учёбы.
// Ни результат пробы, ни скрытые характеристики собеседника сюда не попадают.
fn features(w: &World, r: &Resident, topic: &str, activity: &str) -> [f32; 16] {
    let format = lab::FORMATS.iter().position(|&k| k == activity);
    let x = lab::features(w, r, w.now, topic, format.unwrap_or(0));
    let progress = if format.is_some() {
        &x[17..20]
    } else {
        &[0.; 3]
    };
    [
        x[6],
        x[7],
        x[8],
        x[9],
        w.paths.get(&r.id).map_or(0., |p| p.company / 100.),
        r.traits.extraversion,
        x[10],
        x[11],
        x[12],
        x[13],
        x[14],
        x[15],
        x[16],
        progress[0],
        progress[1],
        progress[2],
    ]
}

// Приглашение — не согласие. Доступность календаря проверяет движок,
// а ответ остаётся неизвестен до исполнения.
pub(super) fn contact(w: &World, r: &Resident, habit: &Choice) -> Option<u32> {
    let free = |id| !w.paths.get(&id).is_some_and(|p| p.booking.is_some());
    if !free(r.id) {
        return None;
    }
    w.residents
        .keys()
        .copied()
        .filter(|&who| {
            free(who)
                && Choice {
                    activity: "invite".into(),
                    who,
                    ..Default::default()
                }
                .validate(w, r, w.now)
                .is_ok()
        })
        .max_by(|a, b| {
            let rank = |id: &u32| r.relations.get(id).copied().unwrap_or(0.);
            (*a == habit.who)
                .cmp(&(*b == habit.who))
                .then_with(|| rank(a).total_cmp(&rank(b)))
        })
}

pub(super) fn offer(
    w: &World,
    r: &Resident,
    end: SimTime,
    item: &ActivityInfo,
    topic: &str,
    peer: Option<u32>,
) -> Result<(Choice, Offer), &'static str> {
    let t = w.now;
    let path = w.paths.get(&r.id);
    let c = Choice {
        activity: item.id.clone(),
        subject: if item.learn {
            topic.to_owned()
        } else {
            String::new()
        },
        who: if item.id == "invite" {
            peer.ok_or("calendar_or_peer")?
        } else {
            0
        },
        ..Default::default()
    };
    c.validate(w, r, t)?;
    if t.plus_minutes(item.minutes) > end {
        return Err("time");
    }
    if path
        .and_then(|p| p.booking.as_ref())
        .is_some_and(|b| b.when >= t && b.when < t.plus_minutes(item.minutes))
    {
        return Err("calendar");
    }
    // В досье стоимость округлена до целых гривен. Для проверки денег
    // воспроизводим priced() в копейках и сверяем с фактическим списанием.
    let subscribed = path
        .and_then(|p| p.course_until)
        .is_some_and(|until| until > t);
    let price_minor = if item.id == "course" && subscribed {
        0
    } else {
        (item.cost as f64 * w.price_level.max(1.) * 100.).round() as i64
    };
    if price_minor > 0 && price_minor > r.cash_minor {
        return Err("cash");
    }
    Ok((
        c,
        Offer {
            action: item.id.clone(),
            minutes: item.minutes,
            price_minor,
            x: features(w, r, topic, &item.id),
            context: None,
        },
    ))
}

// Только своё досье, доступный журнал и отношение самого жителя к
// кандидату. Нет признаков собеседника, будущего ответа, абсолютного
// времени или внутренних баллов привычки. ID используется только для поиска.
pub(super) fn context(
    w: &World,
    r: &Resident,
    item: &ActivityInfo,
    c: &Choice,
    topic: &str,
) -> Context {
    let matching_topic = match c.activity.as_str() {
        "walk" => Some("recovery"),
        "sport" => Some("fitness"),
        "party" => Some("networking"),
        "chores" => Some("cleaning"),
        _ => None,
    };
    let path = w.paths.get(&r.id);
    let weeks_ago = w.now.plus_days(-28);
    let sessions = path
        .into_iter()
        .flat_map(|p| p.history.iter())
        .filter(|e| e.activity == c.activity && e.at >= weeks_ago && e.at <= w.now)
        .count();
    let trust = |v: f32| (v + 1.) * 0.5;
    let own_bond = if c.activity == "invite" {
        path.and_then(|p| p.ties.get(&c.who))
    } else {
        None
    };
    Context {
        relevant_to_skill: item.learn || matching_topic == Some(topic),
        x: [
            r.skill / 100.,
            sessions.min(8) as f32 / 8.,
            u8::from(r.age(w.now) >= 18) as f32,
            trust(r.relations.get(&c.who).copied().unwrap_or_default()),
            trust(own_bond.map_or(0., |b| b.trust)),
            own_bond.map_or(0., |b| b.hurt),
            own_bond.map_or(0, |b| b.meetings.min(4)) as f32 / 4.,
        ],
    }
}

pub(super) fn levels(w: &World, id: u32, topic: &str) -> [f64; 3] {
    let r = &w.residents[&id];
    let p = w.paths.get(&id);
    let fatigue = p.map_or(0., |v| v.fatigue) as f64;
    let company = p.map_or(0., |v| v.company) as f64;
    let trust = p
        .into_iter()
        .flat_map(|v| v.ties.values())
        .map(|tie| tie.trust as f64)
        .sum::<f64>();
    [
        life::effective(w, r, topic, w.now) as f64,
        (0.5 * r.body.energy as f64 + r.body.mood as f64 - 0.25 * fatigue) / 10.,
        -company / 24. + 10. * trust,
    ]
}

// Именно этот путь для Primitive::Leisure вызывает life::free_time и судья.
// Снимок неизменяем; в ветке ровно одно действие без повторного run_until.
pub(super) fn branch(
    w: &World,
    id: u32,
    topic: &str,
    end: SimTime,
    c: &Choice,
    offer: &Offer,
) -> Result<(Outcome, ResolvedAction)> {
    let mut copy = w.clone();
    let t = copy.now;
    let r = &copy.residents[&id];
    let mut action = ResolvedAction::new(c.primitive());
    life::resolve(&copy, r, t, r.cash_minor, c, &mut action);
    ensure!(
        action.ok,
        "Меню расходится с движком: {}: {}",
        c.activity,
        action.note
    );
    ensure!(
        action.minutes == offer.minutes
            && action.minutes > 0
            && t.plus_minutes(action.minutes) <= end
    );
    ensure!(action.cash_delta_for(id) == -offer.price_minor);
    copy.apply(
        t,
        &Event::ActionResolved {
            id,
            intent: c.label(),
            actions: vec![action.clone()],
        },
    );
    ensure!(w.residents[&id].cash_minor - copy.residents[&id].cash_minor == offer.price_minor);
    ensure!(copy.paths[&id].last_session == Some(t));
    let before = levels(w, id, topic);
    let after = levels(&copy, id, topic);
    let mut delta = std::array::from_fn(|i| after[i] - before[i]);
    let mut declined = false;
    if c.activity == "invite" {
        let booking = &copy.paths[&id].booking;
        ensure!(booking == &copy.paths[&c.who].booking);
        if let Some(b) = booking {
            ensure!(b.host == id && b.guest == c.who && b.when > t);
            delta[2] += 0.75;
        } else {
            declined = true;
        }
    }
    Ok((Outcome { delta, declined }, action))
}
