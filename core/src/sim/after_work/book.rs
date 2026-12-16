//! A bounded index of the actual R6 journal, never a second save or a prompt parser.
use super::*;
use anyhow::{bail, ensure};
use std::collections::BTreeMap;

#[derive(Default)]
struct Busy {
    // Resolved wishes sometimes run ahead of the scheduler. Never drop today's
    // intervals on seeing a result stamped tomorrow.
    slots: Vec<(SimTime, SimTime, bool)>,
    chores: Option<i64>,
    contact: Option<i64>,
    served: Vec<i64>,
}

#[derive(Default)]
pub(in crate::sim) struct Book {
    people: BTreeMap<u32, Busy>,
    pub(super) open: BTreeMap<u32, Pending>,
}

#[derive(Clone)]
pub(super) struct Pending {
    pub job: Job,
    pub stage: Stage,
    at: SimTime,
    pub invalid: Option<Reason>,
}

fn marker(fx: &[(u32, Delta)]) -> impl Iterator<Item = (u32, &Receipt)> {
    fx.iter().filter_map(|(who, effect)| match effect {
        Delta::Life { record } => match record.as_ref() {
            Change::AfterWork { receipt } => Some((*who, receipt.as_ref())),
            _ => None,
        },
        _ => None,
    })
}

// The resolved action is the only source of labour costs. A timing receipt
// alone must not be able to stand in for a real R6 session on reopen.
fn session_charged(id: u32, fx: &[(u32, Delta)], at: SimTime, activity: &str, cost: i64) -> bool {
    use crate::model::Stat;
    let [
        (
            a,
            Delta::Stat {
                stat: Stat::Energy,
                d: energy,
            },
        ),
        (
            b,
            Delta::Stat {
                stat: Stat::Mood, ..
            },
        ),
        (c, Delta::Life { record }),
        (d, Delta::Life { record: receipt }),
    ] = fx
    else {
        return false;
    };
    let Change::Session { entry, .. } = record.as_ref() else {
        return false;
    };
    [a, b, c, d].into_iter().all(|i| *i == id)
        && entry.at == at
        && entry.activity == activity
        && entry.minutes == cost
        && matches!(receipt.as_ref(), Change::AfterWork { .. })
        && *energy == if activity == "walk" { 3. } else { -5. }
}

// Only people actually present. Visiting charges the host for the middle
// 90 minutes, not for the visitor's trip. An invitation alone isn't a visit.
fn guests(actor: u32, a: &ResolvedAction, at: SimTime) -> Vec<(u32, SimTime, i64)> {
    if !a.ok {
        return Vec::new();
    }
    match &a.primitive {
        Primitive::Meet { who, .. }
            if a.minutes >= 90
                && a.effects
                    .iter()
                    .any(|(i, d)| i == who && matches!(d, Delta::Remember { .. })) =>
        {
            vec![(*who, at.plus_minutes((a.minutes - 90) / 2), 90)]
        }
        Primitive::Say { to, .. } => vec![(*to, at, a.minutes)],
        Primitive::HostEvent { .. } => a
            .effects
            .iter()
            .filter_map(|(i, d)| {
                (*i != actor && matches!(d,Delta::Relation{with,..} if *with == actor))
                    .then_some((*i, at, a.minutes))
            })
            .collect(),
        Primitive::Leisure { choice } if choice.activity == "party" => a
            .effects
            .iter()
            .filter_map(|(i, d)| {
                (*i != actor && matches!(d, Delta::Remember { .. })).then_some((*i, at, a.minutes))
            })
            .collect(),
        Primitive::Date { .. } | Primitive::Propose { .. } | Primitive::Breakup => a
            .effects
            .iter()
            .filter_map(|(_, d)| match d {
                Delta::Couple { with, .. } | Delta::Uncouple { with } => {
                    Some((*with, at, a.minutes))
                }
                _ => None,
            })
            .collect(),
        _ => Vec::new(),
    }
}

impl Book {
    // Only protect work/contacts in this add-on. Don't silently rewrite R6
    // scheduling or settle a joint action without every actual participant.
    fn protected(&self, id: u32, start: SimTime, n: i64) -> bool {
        n > 0
            && self.people.get(&id).is_some_and(|p| {
                p.slots
                    .iter()
                    .any(|&(s, e, ours)| ours && e > start && s.0 < start.0.saturating_add(n))
            })
    }
    pub(in crate::sim) fn protect_guests(
        &self,
        actor: u32,
        mut at: SimTime,
        actions: &mut [ResolvedAction],
    ) {
        for a in actions {
            if self.protected(actor, at, a.minutes)
                || guests(actor, a, at)
                    .iter()
                    .any(|&(other, start, n)| self.protected(other, start, n))
            {
                a.ok = false;
                a.note = "На это время уже есть планы".into();
                a.minutes = 0;
                a.effects.clear();
                a.price = None;
            }
            at = SimTime(at.0.saturating_add(a.minutes));
        }
    }

    pub(super) fn occupied(&self, id: u32, t: SimTime, end: SimTime) -> bool {
        self.people
            .get(&id)
            .is_some_and(|p| p.slots.iter().any(|&(a, b, _)| a < end && b > t))
    }

    pub(super) fn used(&self, id: u32, t: SimTime) -> i64 {
        let from = day(t) * DAY;
        self.people.get(&id).map_or(0, |p| {
            p.slots
                .iter()
                .map(|(a, b, _)| (b.0.min(from + DAY) - a.0.max(from)).max(0))
                .sum()
        })
    }

    // A new incoming message may arrive AFTER work has started. Do not interrupt
    // the booked minutes, including when reopening inside that interval.
    pub(in crate::sim) fn read_at(&self, id: u32, t: SimTime) -> SimTime {
        self.people
            .get(&id)
            .and_then(|p| {
                p.slots
                    .iter()
                    .find(|&&(a, b, ours)| ours && a <= t && t < b)
            })
            .map_or(t, |s| s.1)
    }

    pub(super) fn covered(&self, id: u32, since: i64) -> bool {
        self.people
            .get(&id)
            .and_then(|p| p.chores)
            .is_some_and(|d| d >= since)
    }

    pub(super) fn free_role(&self, id: u32, t: SimTime) -> bool {
        self.people.get(&id).and_then(|p| p.contact) != Some(day(t))
            && !self.open.values().any(|p| p.job.contains(id))
    }

    pub(super) fn recent(&self, id: u32, d: i64) -> usize {
        self.people
            .get(&id)
            .map_or(0, |p| p.served.iter().filter(|&&x| x >= d - 6).count())
    }

    pub(super) fn may_help(&self, id: u32, d: i64) -> bool {
        self.recent(id, d) < 2 && self.people.get(&id).is_none_or(|p| !p.served.contains(&d))
    }

    fn reserve(&mut self, id: u32, t: SimTime, minutes: i64, ours: bool) {
        if minutes <= 0 {
            return;
        }
        let slots = &mut self.people.entry(id).or_default().slots;
        // At most four primitives per wish and three wishes per reflection in R6.
        slots.retain(|(_, end, _)| end.0 > (day(t) - 5) * DAY);
        slots.push((t, SimTime(t.0.saturating_add(minutes)), ours));
    }

    fn invalidate(&mut self, id: u32, why: Reason) {
        for p in self.open.values_mut().filter(|p| p.job.contains(id)) {
            p.invalid.get_or_insert(why);
        }
    }

    fn advance(&mut self, t: SimTime, id: u32, slip: &Receipt, work: bool) -> Result<()> {
        let Receipt::Help { job, stage, reason } = slip else {
            return Ok(());
        };
        use Stage::*;
        let (o, h) = (job.owner, job.helper);
        ensure!(
            o != h && id == slip.actor() && matches!(job.mode, Mode::Fixed | Mode::Flex),
            "Неверный участник бытовой просьбы"
        );
        ensure!(
            match stage {
                Stop => *reason != Reason::None,
                No => matches!(reason, Reason::Choice | Reason::Occupied),
                _ => *reason == Reason::None,
            },
            "Причина не соответствует этапу просьбы"
        );
        if *stage == Ask {
            ensure!(
                job.day == day(t)
                    && t.minute_of_day() == ASK
                    && self.free_role(o, t)
                    && self.free_role(h, t)
                    && !work,
                "Повторная просьба"
            );
            for i in [o, h] {
                self.people.entry(i).or_default().contact = Some(day(t));
            }
            self.open.insert(
                o,
                Pending {
                    job: job.clone(),
                    stage: Ask,
                    at: t,
                    invalid: None,
                },
            );
            return Ok(());
        }
        let p = self.open.get(&o).context("Просьба уже закрыта")?;
        ensure!(p.job == *job && t >= p.at, "Изменились условия просьбы");
        let valid = match (p.stage, *stage) {
            (Ask, Yes | No) => t.minute_of_day() == ANSWER && day(t) == job.day,
            (Yes, Start) => {
                t.minute_of_day() == WORK
                    && day(t) <= job.last()
                    && work
                    && p.invalid.is_none()
                    && self.may_help(h, day(t))
            }
            (Start, Done) => t == p.at.plus_minutes(COST) && p.invalid.is_none(),
            (Done, Thanks) => t == p.at.plus_minutes(THANKS - DONE) && p.invalid.is_none(),
            (Ask | Yes | Start | Done, Stop) => *reason != Reason::None,
            _ => false,
        };
        ensure!(
            valid && work == (*stage == Start),
            "Неверный порядок бытовой просьбы"
        );
        if *stage == Start {
            let p = self.people.entry(h).or_default();
            p.served.retain(|d| *d >= day(t) - 6);
            p.served.push(day(t));
            p.contact = Some(day(t));
        }
        match stage {
            No | Stop | Thanks => {
                self.open.remove(&o);
            }
            _ => {
                let p = self.open.get_mut(&o).unwrap();
                p.stage = *stage;
                p.at = t;
            }
        }
        Ok(())
    }

    pub(in crate::sim) fn observe(&mut self, t: SimTime, event: &Event) -> Result<()> {
        match event {
            Event::ActionResolved { id, actions, .. } => {
                let mut at = t;
                for a in actions {
                    let mut receipts = marker(&a.effects);
                    let receipt = receipts.next();
                    if let Some((who, r)) = receipt {
                        let Primitive::Leisure { choice } = &a.primitive else {
                            bail!("Для быта нужна сессия")
                        };
                        let (kind, cost) = match r {
                            Receipt::Personal => match choice.activity.as_str() {
                                "practice" => ("practice", 90),
                                "walk" => ("walk", 60),
                                "chores" => ("chores", COST),
                                _ => bail!("Неверное личное занятие"),
                            },
                            Receipt::Help {
                                stage: Stage::Start,
                                ..
                            } => ("chores", COST),
                            _ => bail!("Пропущено начало помощи"),
                        };
                        ensure!(
                            *id == who
                                && a.ok
                                && actions.len() == 1
                                && receipts.next().is_none()
                                && choice.activity == kind
                                && a.minutes == cost
                                && at.minute_of_day() == WORK
                                && !self.occupied(who, at, at.plus_minutes(cost))
                                && session_charged(who, &a.effects, at, kind, cost),
                            "Неподтверждённое занятие"
                        );
                        self.advance(at, *id, r, true)?;
                    }
                    if a.ok {
                        if matches!(&a.primitive,Primitive::Leisure{choice} if choice.activity=="chores")
                            && !matches!(receipt, Some((_, Receipt::Help { .. })))
                        {
                            self.people.entry(*id).or_default().chores = Some(day(at));
                        }
                        for (who, fx) in &a.effects {
                            if matches!(
                                fx,
                                Delta::MoveCity { .. }
                                    | Delta::MoveTo { .. }
                                    | Delta::MoveIntoProperty { .. }
                            ) {
                                self.invalidate(*who, Reason::Moved);
                            }
                        }
                    }
                    for (who, start, n) in guests(*id, a, at) {
                        self.reserve(who, start, n, false);
                    }
                    self.reserve(*id, at, a.minutes, receipt.is_some());
                    at = SimTime(at.0.saturating_add(a.minutes));
                }
            }
            Event::Effects { id, effects, .. } => {
                let mut records = marker(effects);
                if let Some((who, r)) = records.next() {
                    let Receipt::Help { job, stage, .. } = r else {
                        bail!("Нет бытовой просьбы")
                    };
                    ensure!(
                        *id == who && records.next().is_none() && *stage != Stage::Start,
                        "Некорректная запись просьбы"
                    );
                    ensure!(
                        (0..=day(SimTime::from_ymd(9999, 12, 31))).contains(&job.day),
                        "Некорректная дата просьбы"
                    );
                    // Rebuild the entire allowed envelope; no cash, premature
                    // gratitude, double credit or third-party effects on replay.
                    ensure!(r.effects() == *effects, "Следствия просьбы не совпадают");
                    let n = r.minutes();
                    ensure!(
                        n == 0 || !self.occupied(who, t, t.plus_minutes(n)),
                        "Наложение разговора"
                    );
                    self.advance(t, *id, r, false)?;
                    self.reserve(*id, t, n, true);
                    if *stage == Stage::Done {
                        self.people.entry(job.owner).or_default().chores = Some(day(t));
                    }
                }
                for (who, fx) in effects {
                    match fx {
                        Delta::Life { record }
                            if matches!(
                                record.as_ref(),
                                Change::Calendar { attended: true, .. }
                            ) =>
                        {
                            self.reserve(*who, t, 90, false)
                        }
                        Delta::MoveCity { .. }
                        | Delta::MoveTo { .. }
                        | Delta::MoveIntoProperty { .. } => self.invalidate(*who, Reason::Moved),
                        _ => {}
                    }
                }
            }
            Event::God { targets, ops, .. } => {
                for op in ops {
                    let cause = match op {
                        GodOp::MoveCity { .. } => Reason::Moved,
                        GodOp::Kill => Reason::Away,
                        GodOp::SetStat { stat, value } if stat == "health" && *value < 25. => {
                            Reason::Ill
                        }
                        _ => continue,
                    };
                    for &who in targets {
                        self.invalidate(who, cause);
                    }
                }
            }
            Event::StatusLost { id, .. } => self.invalidate(*id, Reason::Moved),
            Event::Died { id, .. } => self.invalidate(*id, Reason::Away),
            Event::HealthMonthly {
                id, new, worsened, ..
            } if !new.is_empty() || !worsened.is_empty() => self.invalidate(*id, Reason::Ill),
            _ => {}
        }
        Ok(())
    }
}
