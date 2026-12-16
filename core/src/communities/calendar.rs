//! Booking is a reversible hold; attendance and minutes are irreversible facts.
//! R6 has a single pair booking, so never overwrite that with a group.
use super::*;

#[derive(Debug, Clone, Copy)]
pub(crate) struct Slot {
    pub(crate) start: Time,
    pub(crate) minutes: i64,
}
impl Slot {
    fn end(self) -> Time {
        self.start.plus_minutes(self.minutes)
    }
    fn overlaps(self, other: Self) -> bool {
        self.start < other.end() && other.start < self.end()
    }
}

impl World {
    /// Half-open interval. Includes occupied time after the meeting starts.
    pub fn community_busy(&self, p: Person, t: Time, minutes: i64) -> bool {
        minutes > 0
            && self.paths.get(&p).is_some_and(|path| {
                path.community_holds
                    .values()
                    .any(|s| s.overlaps(Slot { start: t, minutes }))
            })
    }
}
/// WorkSchedule only gives totals. Use 08:00 + work and study minutes as
/// a conservative local window rather than pretending we know a shift start.
pub(super) fn free(w: &World, p: Person, s: Slot, except: Option<Id>) -> bool {
    let t = s.start;
    if !eligible(w, p, t)
        || w.communities
            .committed
            .get(&p)
            .is_some_and(|until| *until > t)
    {
        return false;
    }
    let r = &w.residents[&p];
    let work = r.occupation.as_ref().map_or_else(
        || {
            if t.weekday() < 5 && r.profession.is_some() {
                480
            } else {
                0
            }
        },
        |j| j.schedule.minutes(t),
    );
    let study = if t.weekday() < 5 && r.studying.is_some() {
        150
    } else {
        0
    };
    if t.minute_of_day() < 480 + work + study || t.minute_of_day() + s.minutes > 22 * 60 {
        return false;
    }
    w.paths.get(&p).is_none_or(|path| {
        !path.booking.as_ref().is_some_and(|b| {
            s.overlaps(Slot {
                start: b.when,
                minutes: 90,
            })
        }) && !path
            .community_holds
            .iter()
            .any(|(id, hold)| Some(*id) != except && s.overlaps(*hold))
            && !path
                .history
                .iter()
                .any(|e| e.minutes > 0 && e.at <= t && e.at.plus_minutes(e.minutes) > t)
    })
}

pub(super) type Paths = Map<Person, life::Path>;
pub(super) fn hold(paths: &mut Paths, p: Person, id: Id, slot: Slot) {
    let b = &mut paths.entry(p).or_default().community_holds;
    b.insert(id, slot);
}
pub(super) fn release(paths: &mut Paths, p: Person, id: Id) {
    if let Some(path) = paths.get_mut(&p) {
        path.community_holds.remove(&id);
    }
}
pub(super) fn spend(paths: &mut Paths, p: Person, id: Id, slot: Slot, social: bool) {
    hold(paths, p, id, slot);
    let path = paths.get_mut(&p).unwrap();
    path.community_holds.retain(|_, s| s.end() > slot.start);
    path.apply(
        slot.start,
        &life::Change::Session {
            // The generic history can be seen outside the club. Never copy its
            // name, topic, messages, other participants or a private reference.
            entry: life::Entry {
                at: slot.start,
                activity: if social { "club_session" } else { "club_work" }.into(),
                subject: String::new(),
                note: if social {
                    "Встреча"
                } else {
                    "Работа с текстом"
                }
                .into(),
                minutes: slot.minutes,
                change: 0.0,
            },
            skill: None,
            strain: slot.minutes as f32 / 45.,
            social: if social { slot.minutes as f32 / 8. } else { 0. },
        },
    );
}

pub(super) fn choose(w: &World, c: &Club, m: &Meeting, p: Person) -> Answer {
    if !free(w, p, m.slot, None) {
        return Answer::No;
    }
    let r = &w.residents[&p];
    let relation = r.relations.get(&c.owner).copied().unwrap_or_default();
    let score = 0.50 * r.traits.extraversion
        + 0.25 * r.traits.openness
        + 0.002 * r.body.energy
        + 0.25 * relation
        - m.slot.minutes as f32 / 600.;
    if r.body.health < 15. || score < 0.46 {
        Answer::No
    } else if score < 0.57 {
        Answer::Later
    } else {
        Answer::Yes
    }
}
