//! Парные контрфакты для одного свободного слота, не для всей недели.
//! Только новые миры в памяти. Одна строка JSONL на исходный мир.
use aiworld_core::{
    events::Event,
    lab,
    life::{self, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, Primitive, ResolvedAction, WakeReason},
    pack::Pack,
    sim::Sim,
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Result, ensure};
use clap::Parser;
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, path::Path};

#[derive(Parser)]
struct Args {
    #[arg(long)]
    seed: u64,
    #[arg(long, default_value_t = 1, value_parser = clap::value_parser!(u32).range(1..))]
    worlds: u32,
    #[arg(long, default_value_t = 12, value_parser = clap::value_parser!(u32).range(2..))]
    people: u32,
    #[arg(long, default_value_t = 5, value_parser = clap::value_parser!(u32).range(1..))]
    weeks: u32,
    /// Записать дополнительные признаки, известные до решения, для протокола v2.
    #[arg(long)]
    context: bool,
}

fn fresh(seed: u64, people: u32) -> Result<Sim> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    Sim::create(
        Path::new(":memory:"),
        Pack::load(&dir)?,
        seed,
        people,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

#[derive(Deserialize, Clone)]
struct ActivityInfo {
    id: String,
    minutes: i64,
    cost: i64,
    learn: bool,
}

// Один раз читаем каталог цен и длительностей из досье нового мира
// (без подписок, до первого хода, в базовых гривнах).
fn catalog(w: &World) -> Result<Vec<ActivityInfo>> {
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
struct Context {
    relevant_to_skill: bool,
    x: [f32; 7],
}

#[derive(Debug, PartialEq, Serialize)]
struct Offer {
    action: String,
    minutes: i64,
    price_minor: i64,
    x: [f32; 16],
    #[serde(skip_serializing_if = "Option::is_none")]
    context: Option<Context>,
}

#[derive(Debug, PartialEq, Serialize)]
struct Outcome {
    delta: [f64; 3],
    declined: bool,
}

#[derive(Debug, PartialEq, Serialize)]
struct Candidate {
    offer: Offer,
    result: Outcome,
}

#[derive(Debug, PartialEq, Serialize)]
struct Point {
    resident: u32,
    start: SimTime,
    at: SimTime,
    end: SimTime,
    subject: String,
    ordinary: String,
    excluded: BTreeMap<String, &'static str>,
    options: Vec<Candidate>,
}

#[derive(Serialize)]
struct Sample {
    seed: u64,
    pack: String,
    initial: String,
    people: u32,
    weeks: u32,
    points: Vec<Point>,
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
fn contact(w: &World, r: &Resident, habit: &Choice) -> Option<u32> {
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

fn offer(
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
fn context(w: &World, r: &Resident, item: &ActivityInfo, c: &Choice, topic: &str) -> Context {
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

fn levels(w: &World, id: u32, topic: &str) -> [f64; 3] {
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
fn branch(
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

fn point(
    w: &World,
    id: u32,
    start: SimTime,
    menu: &[ActivityInfo],
    normal: Option<&ResolvedAction>,
    with_context: bool,
) -> Result<Option<Point>> {
    let r = &w.residents[&id];
    let at = w.now;
    let end = start.plus_days(1);
    if !life::available(r, at)
        || at < start
        || at >= end
        || w.paths.get(&id).is_some_and(|p| {
            p.pending.is_some()
                || p.last_session
                    .is_some_and(|last| at.0 - last.0 < MIN_PER_DAY)
        })
    {
        return Ok(None);
    }
    let habit = life::habit(w, r, at);
    let subject = if habit.subject.is_empty() {
        life::field(r).to_owned()
    } else {
        habit.subject.clone()
    };
    let peer = contact(w, r, &habit);
    let mut options = vec![];
    let mut excluded = BTreeMap::new();
    let mut ordinary = "wait".to_owned();
    for item in menu {
        let (choice, mut proposal) = match offer(w, r, end, item, &subject, peer) {
            Ok(v) => v,
            Err(reason) => {
                excluded.insert(item.id.clone(), reason);
                continue;
            }
        };
        if with_context {
            proposal.context = Some(context(w, r, item, &choice, &subject));
        }
        let (result, action) = branch(w, id, &subject, end, &choice, &proposal)?;
        if let Some(ctx) = &proposal.context {
            ensure!(
                ctx.relevant_to_skill || result.delta[0] == 0.,
                "Действие поменяло навык, хотя не затрагивает тему"
            );
            if choice.activity == "invite" {
                ensure!(result.delta == [0., 0., if result.declined { 0. } else { 0.75 }]);
            }
        }
        if normal.is_some_and(|a| *a == action) {
            ordinary = choice.activity;
        }
        options.push(Candidate {
            offer: proposal,
            result,
        });
    }
    ensure!(normal.is_none() == (ordinary == "wait"));
    if options
        .iter()
        .filter(|c| c.offer.action != ordinary)
        .count()
        < 2
    {
        return Ok(None);
    }
    options.sort_by(|a, b| a.offer.action.cmp(&b.offer.action));
    Ok(Some(Point {
        resident: id,
        start,
        at,
        end,
        subject,
        ordinary,
        excluded,
        options,
    }))
}

fn generate(seed: u64, people: u32, weeks: u32, with_context: bool) -> Result<Sample> {
    let mut sim = fresh(seed, people)?;
    let menu = catalog(&sim.world)?;
    let initial = format!("{:016x}", sim.world.digest());
    sim.run_until(sim.world.start.plus_days(7 * i64::from(weeks)))?;
    let events = sim.store.load_events()?;
    let mut w = World::default();
    let mut points = Vec::new();
    let mut log = events.iter().peekable();
    // Только префикс журнала. Сначала расходуем время основных намерений,
    // как в Sim::reflect. События досуга используются только для сверки.
    while let Some((start, event)) = log.next() {
        w.apply(*start, event);
        let Event::Reflected {
            id,
            reason: WakeReason::Weekly,
            intents,
            source,
            ..
        } = event
        else {
            continue;
        };
        if source.as_deref() != Some("mock-v1") || intents.len() >= 3 {
            continue;
        }
        let mut clock = *start;
        let mut explicit = false;
        for _ in intents {
            let Some((
                t,
                ev @ Event::ActionResolved {
                    id: actor, actions, ..
                },
            )) = log.next()
            else {
                anyhow::bail!("Пропущено основное намерение")
            };
            ensure!(id == actor && *t == clock);
            explicit |= actions.iter().any(|a| {
                matches!(
                    a.primitive,
                    Primitive::Leisure { .. }
                        | Primitive::SpendTime {
                            activity: Activity::Study,
                            ..
                        }
                )
            });
            w.apply(*t, ev);
            clock = clock.plus_minutes(actions.iter().map(|a| a.minutes).sum());
        }
        let end = start.plus_days(1);
        if explicit || clock >= end {
            continue;
        }
        w.price_level = sim.pack.inflation_at(*start);
        w.now = clock;
        let ordinary = life::free_time(&w, &w.residents[id], clock, end);
        let logged = match log.peek() {
            Some((
                t,
                Event::ActionResolved {
                    id: actor, actions, ..
                },
            )) if t == &clock && actor == id && actions.len() == 1 => actions.first(),
            _ => None,
        };
        ensure!(
            ordinary.as_ref() == logged,
            "Досуг отличается от исходного журнала"
        );
        if let Some(p) = point(&w, *id, *start, &menu, ordinary.as_ref(), with_context)? {
            points.push(p);
        }
    }
    ensure!(
        w.digest() == sim.world.digest(),
        "Ветки изменили исходный мир"
    );
    Ok(Sample {
        seed,
        pack: format!("{:016x}", sim.pack.hash),
        initial,
        people,
        weeks,
        points,
    })
}

fn main() -> Result<()> {
    let args = Args::parse();
    for offset in 0..args.worlds {
        let seed = args
            .seed
            .checked_add(u64::from(offset))
            .ok_or_else(|| anyhow::anyhow!("seed вне диапазона"))?;
        println!(
            "{}",
            serde_json::to_string(&generate(seed, args.people, args.weeks, args.context)?)?
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use aiworld_core::life::Booking;

    fn setup() -> Result<(Sim, Vec<ActivityInfo>)> {
        let mut s = fresh(25000, 8)?;
        let menu = catalog(&s.world)?;
        // Только для граничных тестов; реальные выборки не редактируются.
        let t = s.world.now;
        for id in 1..=8 {
            let r = s.world.residents.get_mut(&id).unwrap();
            r.born = t.plus_days(-25 * 365);
            r.city = "kyiv".into();
            r.cash_minor = 1_000_000;
        }
        s.world.price_level = s.pack.inflation_at(t);
        Ok((s, menu))
    }

    fn examine(w: &World, start: SimTime, menu: &[ActivityInfo]) -> Result<Option<Point>> {
        let normal = life::free_time(w, &w.residents[&1], w.now, start.plus_days(1));
        point(w, 1, start, menu, normal.as_ref(), false)
    }

    #[test]
    fn repeat_fresh_world_and_replay_weekly_clock() -> Result<()> {
        let a = generate(25000, 8, 2, false)?;
        let b = generate(25000, 8, 2, false)?;
        ensure!(serde_json::to_vec(&a)? == serde_json::to_vec(&b)?);
        ensure!(a.points.iter().any(|p| p.at > p.start));
        for p in a.points {
            ensure!(p.end == p.start.plus_days(1));
            ensure!(
                p.options
                    .iter()
                    .all(|o| p.at.plus_minutes(o.offer.minutes) <= p.end)
            );
            ensure!(
                p.options
                    .iter()
                    .filter(|o| o.offer.action != p.ordinary)
                    .count()
                    >= 2
            );
        }
        Ok(())
    }

    #[test]
    fn branch_order_is_irrelevant_and_matches_act_now() -> Result<()> {
        let (mut sim, mut menu) = setup()?;
        let t = sim.world.now;
        let digest = sim.world.digest();
        let forward = examine(&sim.world, t, &menu)?.unwrap();
        menu.reverse();
        assert_eq!(forward, examine(&sim.world, t, &menu)?.unwrap());
        assert_eq!(digest, sim.world.digest());
        let paid = menu.iter().find(|v| v.id == "mentor").unwrap();
        let w = &sim.world;
        let (c, quote) = offer(w, &w.residents[&1], t.plus_days(1), paid, "coding", None).unwrap();
        let (out, logged) = branch(w, 1, "coding", t.plus_days(1), &c, &quote)?;
        let before = levels(w, 1, "coding");
        let action = sim.act_now(1, &c.label(), vec![c.primitive()], t)?;
        assert_eq!(action, vec![logged]);
        let after = levels(&sim.world, 1, "coding");
        assert_eq!(out.delta, std::array::from_fn(|i| after[i] - before[i]));
        assert!(examine(&sim.world, t, &menu)?.is_none());
        Ok(())
    }

    #[test]
    fn pending_busy_unavailable_and_short_slot_never_offer_a_move() -> Result<()> {
        let (mut sim, menu) = setup()?;
        let t = sim.world.now;
        let turn = Choice {
            activity: "walk".into(),
            ..Default::default()
        };
        sim.set_turn(1, Some(turn.clone()))?;
        assert!(examine(&sim.world, t, &menu)?.is_none());
        assert_eq!(sim.world.paths[&1].pending.as_ref(), Some(&turn));
        sim.set_turn(1, None)?;
        let w = &mut sim.world;
        w.paths.entry(1).or_default().last_session = Some(t.plus_days(-1).plus_minutes(1));
        assert!(examine(w, t, &menu)?.is_none());
        w.paths.get_mut(&1).unwrap().last_session = Some(t.plus_days(-1));
        assert!(examine(w, t, &menu)?.is_some());
        assert!(examine(w, t.plus_days(-1).plus_minutes(10), &menu)?.is_none());
        w.residents.get_mut(&1).unwrap().jail_until = Some(t.plus_days(2));
        assert!(examine(w, t, &menu)?.is_none());
        Ok(())
    }

    #[test]
    fn precise_cost_subscription_and_calendar_boundaries() -> Result<()> {
        let (mut sim, menu) = setup()?;
        let w = &mut sim.world;
        let t = w.now;
        w.price_level = 1.001;
        let item = menu.iter().find(|v| v.id == "course").unwrap();
        let quote = |w: &World, minutes| {
            offer(
                w,
                &w.residents[&1],
                t.plus_minutes(minutes),
                item,
                "coding",
                None,
            )
        };
        w.residents.get_mut(&1).unwrap().cash_minor = 15014;
        assert_eq!(quote(w, 90).unwrap_err(), "cash");
        w.residents.get_mut(&1).unwrap().cash_minor = 15015;
        assert_eq!(quote(w, 90).unwrap().1.price_minor, 15015);
        assert_eq!(quote(w, 89).unwrap_err(), "time");
        w.paths.entry(1).or_default().course_until = Some(t.plus_minutes(1));
        w.residents.get_mut(&1).unwrap().cash_minor = 0;
        let (c, free) = quote(w, 90).unwrap();
        assert_eq!(free.price_minor, 0);
        branch(w, 1, "coding", t.plus_minutes(90), &c, &free)?;
        w.paths.get_mut(&1).unwrap().course_until = Some(t);
        assert_eq!(quote(w, 90).unwrap_err(), "cash");
        w.residents.get_mut(&1).unwrap().cash_minor = 15015;
        let mut booking = Booking {
            host: 1,
            guest: 2,
            when: t.plus_minutes(89),
            place: "Парк".into(),
        };
        w.paths.get_mut(&1).unwrap().booking = Some(booking.clone());
        assert_eq!(quote(w, 90).unwrap_err(), "calendar");
        assert!(contact(w, &w.residents[&1], &Choice::default()).is_none());
        booking.when = t.plus_minutes(90);
        w.paths.get_mut(&1).unwrap().booking = Some(booking);
        assert!(quote(w, 90).is_ok());
        Ok(())
    }

    #[test]
    fn habitual_action_may_not_fit_but_short_alternatives_do() -> Result<()> {
        let (mut sim, menu) = setup()?;
        let w = &mut sim.world;
        let t = w.now;
        // В конце окна привычное действие может не поместиться. Нельзя
        // добавить ему время или выдать другую ветку за обычное поведение.
        for day in 0..32 {
            w.now = t.plus_days(day);
            let start = w.now.plus_days(-1).plus_minutes(45);
            let p = examine(w, start, &menu)?.unwrap();
            assert_eq!(p.excluded["walk"], "time");
            assert!(p.options.iter().any(|c| c.offer.action == "video"));
            if p.ordinary == "wait" {
                assert!(life::free_time(w, &w.residents[&1], w.now, p.end).is_none());
                assert!(p.options.len() >= 2);
                // После потери одной минуты остаётся только приглашение.
                assert!(examine(w, start.plus_minutes(-1), &menu)?.is_none());
                return Ok(());
            }
        }
        anyhow::bail!("Не найдено контрольное состояние")
    }

    #[test]
    fn context_is_own_visible_history_and_same_goal() -> Result<()> {
        let (mut sim, menu) = setup()?;
        let w = &mut sim.world;
        let t = w.now;
        let walk = menu.iter().find(|a| a.id == "walk").unwrap();
        let invite = menu.iter().find(|a| a.id == "invite").unwrap();
        let history = &mut w.paths.entry(1).or_default().history;
        for minutes in [-28 * MIN_PER_DAY, 1, -29 * MIN_PER_DAY] {
            history.push(life::Entry {
                at: t.plus_minutes(minutes),
                activity: "walk".into(),
                subject: "recovery".into(),
                note: String::new(),
                change: 0.,
                minutes: 60,
            });
        }
        let c = Choice {
            activity: "walk".into(),
            ..Default::default()
        };
        let walk_recovery = context(w, &w.residents[&1], walk, &c, "recovery");
        assert!(walk_recovery.relevant_to_skill);
        assert_eq!(walk_recovery.x[1], 1. / 8.);
        assert!(!context(w, &w.residents[&1], walk, &c, "coding").relevant_to_skill);
        let c = Choice {
            activity: "invite".into(),
            who: 2,
            ..Default::default()
        };
        let before = context(w, &w.residents[&1], invite, &c, "recovery");
        let peer = w.residents.get_mut(&2).unwrap();
        peer.relations.insert(1, 0.7);
        peer.body.mood = 100.;
        peer.traits.extraversion = 1.;
        assert_eq!(before, context(w, &w.residents[&1], invite, &c, "recovery"));
        w.residents.get_mut(&1).unwrap().relations.insert(2, 0.4);
        let after = context(w, &w.residents[&1], invite, &c, "recovery");
        assert_eq!(after.x[3], 0.7);
        assert!(!after.relevant_to_skill);
        Ok(())
    }

    #[test]
    fn invitation_costs_time_even_if_declined() -> Result<()> {
        let (mut sim, menu) = setup()?;
        let w = &mut sim.world;
        let t = w.now;
        let item = menu.iter().find(|v| v.id == "invite").unwrap();
        let mut seen = [false; 2];
        for d in 0..64 {
            w.now = t.plus_days(d);
            let end = w.now.plus_days(1);
            let (c, proposal) = offer(w, &w.residents[&1], end, item, "coding", Some(2)).unwrap();
            let (out, action) = branch(w, 1, "coding", end, &c, &proposal)?;
            assert!(action.ok && action.minutes == 10);
            assert_eq!(out.delta[2], if out.declined { 0. } else { 0.75 });
            seen[usize::from(out.declined)] = true;
            if seen == [true, true] {
                break;
            }
        }
        assert_eq!(seen, [true, true]);
        w.paths.entry(2).or_default().booking = Some(Booking {
            host: 3,
            guest: 2,
            when: w.now.plus_days(2),
            place: "Парк".into(),
        });
        let usual = Choice {
            activity: "invite".into(),
            who: 2,
            ..Default::default()
        };
        assert_ne!(contact(w, &w.residents[&1], &usual), Some(2));
        Ok(())
    }
}
