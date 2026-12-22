//! Optional alternatives in ONE free weekly slot. Native actions, clocks and money;
//! no accounts or parallel order ledger. Observed quiet is a proxy, not a preference.
use crate::{
    judge::Judge,
    life::{self, Choice},
    mind::DecisionContext,
    model::{Delta, Primitive, ResolvedAction, Tier},
    rng::mix,
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::Result;

/// Host adapter for other modules that own reservations. Must be read-only.
pub type HostWindow = fn(&World, u32, SimTime, i64) -> bool;
pub(crate) const INTENT: &str = "Без сети · ";
pub(crate) fn enabled() -> bool {
    std::env::var("AIWORLD_NET_INCLUSION").as_deref() == Ok("1")
}

fn has(r: &Resident, key: &str, t: SimTime) -> bool {
    r.items.iter().any(|x| {
        x.category == key
            && x.bought_at <= t
            && (x.valid_days == 0
                || (x.valid_days > 0
                    && t.0.saturating_sub(x.bought_at.0)
                        < x.valid_days.saturating_mul(MIN_PER_DAY)))
    })
}
fn connected(r: &Resident, t: SimTime) -> bool {
    (has(r, "smartphone", t) && has(r, "mobile_plan_month", t))
        || (r.away_now(t).is_none()
            && (has(r, "laptop", t) || has(r, "desktop_pc", t))
            && has(r, "internet_home_month", t))
}
fn quiet(r: &Resident) -> bool {
    r.life.reflections >= 2
        && u64::from(r.life.posts) + u64::from(r.life.messages_sent)
            <= u64::from(r.life.reflections) / 4
}
fn fits(t: SimTime, n: i64, work: i64, study: bool) -> bool {
    let start = t.minute_of_day();
    let end = start.saturating_add(n);
    let bound = 540 + work + if study { 150 } else { 0 };
    n > 0 && start >= 420 && end <= 1380 && (bound == 540 || end <= 540 || start >= bound)
}
fn free(w: &World, r: &Resident, t: SimTime, n: i64) -> bool {
    let work = r.occupation.as_ref().map_or_else(
        || {
            if r.profession.is_some() && t.weekday() < 5 {
                480
            } else {
                0
            }
        },
        |o| o.schedule.minutes(t),
    );
    life::available(r, t)
        && !r.real
        && r.away_now(t).is_none()
        && r.body.energy >= 25.0
        && fits(t, n, work, r.studying.is_some() && t.weekday() < 5)
        && !w.paths.get(&r.id).is_some_and(|p| {
            p.fatigue > 80.0
                || p.last_session
                    .is_some_and(|last| t.0.saturating_sub(last.0) < MIN_PER_DAY)
                || p.booking.as_ref().is_some_and(|b| {
                    t.0 < b.when.0.saturating_add(120) && b.when.0 < t.0.saturating_add(n)
                })
        })
}
/// Replaces, never adds to, a free slot. A missed meeting can cost time without a
/// friendship effect. Judge chooses the actual price/permission/results.
pub(crate) fn offer(
    w: &World,
    id: u32,
    t: SimTime,
    end: SimTime,
    judge: &Judge<'_>,
    ctx: &DecisionContext,
    guard: Option<HostWindow>,
) -> Result<Option<(String, ResolvedAction)>> {
    let Some(r) = w.residents.get(&id) else {
        return Ok(None);
    };
    if guard.is_none() && judge.store.has_event_kind("attention")? {
        return Ok(None);
    }
    let allowed = |who, n| guard.is_none_or(|f| f(w, who, t, n));
    if (connected(r, t) && !quiet(r)) || !free(w, r, t, 1) {
        return Ok(None);
    }
    let week = t.0.div_euclid(10080) as u64;
    let key = mix(w.seed, mix(id.into(), week));
    for j in 0..3 {
        let (label, primitive, peer, n) = match (key % 3 + j) % 3 {
            0 => (
                "Книга в читальном зале",
                Choice {
                    activity: "book".into(),
                    subject: life::field(r).into(),
                    ..Default::default()
                }
                .primitive(),
                None,
                75,
            ),
            1 => {
                // Ordinary, nonromantic introductions; no access to private conversations.
                let peer = w
                    .residents
                    .values()
                    .filter(|p| {
                        r.can_talk_here(p, t)
                            && p.age(t) >= 18
                            && r.age(t) >= 18
                            && free(w, p, t, 120)
                            && allowed(p.id, 120)
                    })
                    .min_by_key(|p| mix(key, p.id.into()));
                let Some(p) = peer else { continue };
                (
                    "Знакомство в районном сквере",
                    Primitive::Meet {
                        who: p.id,
                        place: "районный сквер".into(),
                    },
                    Some(p.id),
                    120,
                )
            }
            _ => {
                if has(r, "transit_pass_month", t) || r.cash_minor <= 0 {
                    continue;
                }
                let Some(item) = judge
                    .pack
                    .item_or_standard("transit_pass_month", Tier::Budget)
                else {
                    continue;
                };
                (
                    "Проездной в кассе",
                    Primitive::Buy {
                        category: "transit_pass_month".into(),
                        tier: Tier::Budget,
                        seller: None,
                    },
                    None,
                    item.minutes,
                )
            }
        };
        if !allowed(id, n) || !free(w, r, t, n) || t.0.saturating_add(n) > end.0 {
            continue;
        }
        let intent = format!("{INTENT}{label}");
        let mut actions = judge.resolve(w, id, &intent, &[primitive], t, ctx)?;
        if actions.len() != 1 {
            continue;
        }
        let mut a = actions.pop().unwrap();
        if a.minutes < 0 || a.minutes > n {
            continue;
        }
        // Do not claim the right to a second leisure slot on the same date.
        if a.ok && a.minutes > 0 && !matches!(a.primitive, Primitive::Leisure { .. }) {
            a.effects.push((id, life::delta(life::Change::Busy)));
        }
        if let Some(peer) = peer.filter(|&p| {
            a.ok && a
                .effects
                .iter()
                .any(|(actor, d)| *actor == p && matches!(d,Delta::Relation{with,..} if *with==id))
        }) {
            a.effects.push((peer, life::delta(life::Change::Busy)));
        }
        return Ok(Some((intent, a)));
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        mind::{Brain, CacheMode},
        mock::MockMind,
        model::WorkSchedule,
        pack::Pack,
        sim::Sim,
        world::OwnedItem,
    };
    use std::path::Path;
    fn world() -> Sim {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        Sim::create(
            Path::new(":memory:"),
            Pack::load(&root).unwrap(),
            176011,
            8,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap()
    }
    #[test]
    fn device_and_plan_must_coexist_now() {
        let mut sim = world();
        let r = sim.world.residents.get_mut(&1).unwrap();
        r.items.clear();
        let item = |category: &str, at: i64, days: i64| OwnedItem {
            category: category.into(),
            tier: Tier::Standard,
            bought_at: SimTime(at),
            valid_days: days,
        };
        r.items.push(item("smartphone", 0, 0));
        assert!(!connected(r, SimTime(10)));
        r.items.push(item("mobile_plan_month", 30, 1));
        assert!(!connected(r, SimTime(29)));
        assert!(connected(r, SimTime(30)));
        assert!(connected(r, SimTime(1469)));
        assert!(!connected(r, SimTime(1470)));
        r.items.push(item("internet_home_month", 0, 30));
        assert!(!connected(r, SimTime(1470)));
        r.items.push(item("laptop", 1470, 0));
        assert!(connected(r, SimTime(1470)));
        r.away = Some(("away".into(), SimTime(1600)));
        assert!(!connected(r, SimTime(1470)));
        r.life.posts = 0;
        r.life.messages_sent = 0;
        r.life.reflections = 0;
        assert!(!quiet(r));
        r.life.reflections = 4;
        assert!(quiet(r));
        r.life.messages_sent = 2;
        assert!(!quiet(r));
    }
    #[test]
    fn shift_rotation_sleep_booking_and_protection() {
        let mut sim = world();
        let w = &mut sim.world;
        let r = w.residents.get_mut(&1).unwrap();
        r.occupation = Some(crate::model::Occupation {
            field: "service".into(),
            schedule: WorkSchedule::Shifts,
        });
        r.body.energy = 90.0;
        r.studying = None;
        assert!(!free(w, &w.residents[&1], SimTime(900), 75)); // two on
        let off = SimTime(2 * MIN_PER_DAY + 900);
        assert!(free(w, &w.residents[&1], off, 75)); // two off
        w.paths.entry(1).or_default().booking = Some(life::Booking {
            host: 1,
            guest: 2,
            when: off.plus_minutes(74),
            place: "park".into(),
        });
        assert!(!free(w, &w.residents[&1], off, 75));
        assert!(free(w, &w.residents[&1], off, 74));
        assert!(!free(w, &w.residents[&1], off.plus_minutes(100), 5));
        w.paths.get_mut(&1).unwrap().booking = None;
        w.residents.get_mut(&1).unwrap().real = true;
        assert!(!free(w, &w.residents[&1], off, 1));
    }
    #[test]
    fn poor_customer_does_not_pay_or_gain_pass() {
        let mut sim = world();
        let id = 1;
        let t = SimTime(6 * MIN_PER_DAY + 1100);
        let r = sim.world.residents.get_mut(&id).unwrap();
        r.cash_minor = 1;
        r.items.clear();
        r.profession = None;
        r.occupation = None;
        r.body.energy = 90.0;
        sim.world.seed = (0..1000)
            .find(|seed| mix(*seed, mix(id.into(), 0)) % 3 == 2)
            .unwrap();
        let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
        let judge = Judge {
            brain: &brain,
            pack: &sim.pack,
            store: &sim.store,
        };
        let (_, act) = offer(
            &sim.world,
            id,
            t,
            t.plus_minutes(180),
            &judge,
            &DecisionContext::default(),
            None,
        )
        .unwrap()
        .unwrap();
        assert!(matches!(act.primitive, Primitive::Buy { .. }) && !act.ok);
        assert!(act.effects.is_empty());
    }
    #[test]
    fn peer_guard_denies_or_allows_independently() {
        let mut sim = world();
        let id = 1;
        let t = SimTime(6 * MIN_PER_DAY + 1100);
        let city = sim.world.residents[&1].city.clone();
        let district = sim.world.residents[&1].district.clone();
        for (i, r) in &mut sim.world.residents {
            r.city = city.clone();
            r.district = district.clone();
            r.body.energy = 95.0;
            r.born = SimTime(-20_000_000);
            r.profession = None;
            r.occupation = None;
            r.items.clear();
            r.alive = *i <= 2;
        }
        let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
        let judge = Judge {
            brain: &brain,
            pack: &sim.pack,
            store: &sim.store,
        };
        let ctx = DecisionContext::default();
        let mut seen = 0;
        for seed in 0..128 {
            sim.world.seed = seed;
            if mix(seed, mix(id.into(), 0)) % 3 != 1 {
                continue;
            }
            let denied = offer(
                &sim.world,
                id,
                t,
                t.plus_minutes(180),
                &judge,
                &ctx,
                Some(|_, who, _, _| who != 2),
            )
            .unwrap()
            .unwrap()
            .1;
            assert!(!matches!(denied.primitive, Primitive::Meet { .. }));
            let allowed = offer(&sim.world, id, t, t.plus_minutes(180), &judge, &ctx, None)
                .unwrap()
                .unwrap()
                .1;
            assert!(matches!(allowed.primitive, Primitive::Meet { who: 2, .. }));
            if allowed
                .effects
                .iter()
                .any(|(who, d)| *who == 2 && matches!(d, Delta::Relation { with: 1, .. }))
            {
                assert!(allowed.effects.iter().any(|(who, d)| *who == 2
                    && matches!(d,Delta::Life{record} if matches!(**record,life::Change::Busy))));
                seen += 1;
            }
        }
        assert!(
            seen > 0,
            "controlled native meetings should record a real two-way change"
        );
        let nothing = offer(
            &sim.world,
            id,
            t,
            t.plus_minutes(180),
            &judge,
            &ctx,
            Some(|_, _, _, _| false),
        )
        .unwrap();
        assert!(nothing.is_none());
    }
    #[test]
    fn protected_intervals_are_half_open() {
        assert!(fits(SimTime(480), 60, 660, false));
        assert!(!fits(SimTime(480), 61, 660, false));
        assert!(!fits(SimTime(1199), 2, 660, false));
        assert!(fits(SimTime(1200), 120, 660, false));
        assert!(!fits(SimTime(1200), 120, 660, true));
        assert!(fits(SimTime(1300), 80, 0, false));
        assert!(!fits(SimTime(1300), 81, 0, false));
        assert!(!fits(SimTime(419), 60, 0, false));
        assert!(!fits(SimTime(800), 0, 0, false));
    }
}
