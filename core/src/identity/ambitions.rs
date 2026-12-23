//! Adapted from #8: only the owner's observed outcomes, bounded evidence,
//! distinct days, room to change course. No stored "aim" alongside Agenda.
//! Only the mastery axis is actionable here: no new social/financial powers.
use crate::{
    life::{Change, SUBJECTS},
    model::{Delta, Primitive, ResolvedAction},
    time::{MIN_PER_DAY, SimTime},
};
use std::collections::{BTreeMap, VecDeque};

/// Actor-local event locator: #resident/A1 is the first primitive of their
/// first ActionResolved. Count all primitives (even failures and no-ops).
#[derive(Default, Debug, Clone)]
pub(crate) struct Experience {
    serial: u64,
    plans: BTreeMap<u32, (SimTime, u64)>,
    lessons: VecDeque<Lesson>,
}

#[derive(Debug, Clone, Copy)]
struct Lesson {
    at: SimTime,
    serial: u64,
    topic: &'static str,
    form: &'static str,
    result: Outcome,
}

#[derive(Debug, Clone, Copy, PartialEq)]
enum Outcome {
    Progress,
    Flat,
    Refused,
}

impl Experience {
    pub(crate) fn plan(&mut self, id: u32, t: SimTime, active: bool) {
        if active {
            self.plans.insert(id, (t, self.serial));
        } else {
            self.plans.remove(&id);
        }
    }

    pub(super) fn plan_event(&self, id: u32, t: SimTime) -> Option<u64> {
        let (at, serial) = *self.plans.get(&id)?;
        (at <= t).then_some(serial)
    }

    pub(crate) fn record(&mut self, at: SimTime, a: &ResolvedAction) {
        self.serial += 1;
        let choice = match &a.primitive {
            Primitive::Leisure { choice }
            | Primitive::LocalMethod { action: crate::innovation::Operation::Use { choice } } => choice,
            _ => return,
        };
        let Some(form) = [
            "book",
            "practice",
            "video",
            "course",
            "mentor",
            "conference",
        ]
        .into_iter()
        .find(|&f| f == choice.activity) else {
            return;
        };
        let Some(&(topic, ..)) = SUBJECTS.iter().find(|s| s.0 == choice.subject) else {
            return;
        };
        let result = if a.ok {
            // The action's note, intent and stories from others are NOT evidence.
            let Some(gain) = a.effects.iter().find_map(|(_, delta)| match delta {
                Delta::Life { record } => match record.as_ref() {
                    Change::Session { entry, .. }
                        if entry.subject == topic && entry.activity == form =>
                    {
                        Some(entry.change)
                    }
                    _ => None,
                },
                _ => None,
            }) else {
                return;
            };
            if gain > 0.01 {
                Outcome::Progress
            } else {
                Outcome::Flat
            }
        } else {
            Outcome::Refused
        };
        if self.lessons.len() == 32 {
            self.lessons.pop_front();
        }
        self.lessons.push_back(Lesson {
            at,
            serial: self.serial,
            topic,
            form,
            result,
        });
    }

    /// Bound the influence of one bad day. The current slot can be later
    /// than the scheduler's world clock; never read ahead of the slot.
    pub(super) fn evidence(&self, t: SimTime, topic: &str) -> Evidence {
        let mut e = Evidence::default();
        let mut bad_day = None;
        for l in self
            .lessons
            .iter()
            .rev()
            .filter(|l| l.topic == topic && l.at <= t && l.at >= t.plus_days(-90))
        {
            let recent = l.at >= t.plus_days(-28);
            if recent && l.result == Outcome::Refused {
                e.refused.get_or_insert(l.serial);
                if let Some(i) = FORMS.iter().position(|&f| f == l.form) {
                    e.blocked[i] = true;
                }
            }
            if l.result != Outcome::Refused && e.last.is_none() {
                e.last = Some((l.at, l.serial, l.form));
            }
            if recent && l.result != Outcome::Progress && e.setbacks < 2 {
                let day = l.at.0.div_euclid(MIN_PER_DAY);
                if bad_day != Some(day) {
                    e.setbacks += 1;
                    bad_day = Some(day);
                    e.bad_event = Some(l.serial);
                }
            }
        }
        e
    }
}

pub(super) const FORMS: [&str; 3] = ["practice", "book", "video"];

#[derive(Default)]
pub(super) struct Evidence {
    pub last: Option<(SimTime, u64, &'static str)>,
    pub refused: Option<u64>,
    pub bad_event: Option<u64>,
    pub blocked: [bool; 3],
    pub setbacks: u8,
}
