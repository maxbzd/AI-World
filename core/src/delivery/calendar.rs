use super::*;
use crate::{model::ResolvedAction, sim::weekly_phase, time::MIN_PER_WEEK};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Trip {
    pub order_id: i64,
    pub resident_id: ResidentId,
    pub start: i64,
    pub eta: i64,
    pub end: i64,
}

impl Book {
    // R6 may have already written an action whose clock runs ahead of now.
    // Keep a conservative horizon, not another copy of the actions.
    pub(crate) fn action_time(&mut self, id: u32, t: SimTime, actions: &[ResolvedAction]) {
        let end = actions
            .iter()
            .fold(t.0, |x, a| x.saturating_add(a.minutes.max(0)));
        if end > t.0 {
            self.occupied(id, end)
        }
    }
    pub(crate) fn occupied(&mut self, id: u32, end: i64) {
        let entry = self.native_until.entry(id).or_default();
        *entry = (*entry).max(end);
    }
    pub(crate) fn after_trip(&self, id: u32, t: SimTime) -> SimTime {
        match self.trips.get(&id) {
            Some(trip) if (trip.start..trip.end).contains(&t.0) => SimTime(trip.end),
            _ => t,
        }
    }
    pub(crate) fn blocks(&self, id: u32, t: SimTime, duration: i64) -> bool {
        self.at_door
            .get(&id)
            .is_some_and(|m| t.0 <= *m && t.0.saturating_add(duration.max(1)) > *m)
            || self.trips.get(&id).is_some_and(|trip| {
                t.0 < trip.end && t.0.saturating_add(duration.max(1)) > trip.start
            })
    }
}

fn free(w: &World, id: u32, start: SimTime, duration: i64) -> bool {
    let Some(r) = person(w, id, start) else {
        return false;
    };
    let end = start.0 + duration;
    let day = start.0 - start.minute_of_day();
    // R6 life::week gives work/study lengths, not precise hours.
    // Keep a documented conservative slot from 09:00 plus weekday study.
    let job = r.occupation.as_ref().map_or_else(
        || {
            if (r.profession.is_some() || r.employer.is_some()) && start.weekday() < 5 {
                480
            } else {
                0
            }
        },
        |job| job.schedule.minutes(start),
    );
    let busy = job
        + if r.studying.is_some() && start.weekday() < 5 {
            150
        } else {
            0
        };
    let hits = |t: SimTime| (start.0..end).contains(&t.0);
    let meeting = w.paths.get(&id).and_then(|p| p.booking.as_ref());
    let shift = day + 9 * 60;
    !(r.away_now(start).is_some()
        || start.minute_of_day() < 7 * 60
        || end > day + 22 * 60
        || (busy > 0 && start.0 < shift + busy && end > shift)
        || w.delivery.blocks(id, start, duration)
        || w.delivery
            .native_until
            .get(&id)
            .is_some_and(|&until| until > start.0)
        || meeting.is_some_and(|b| b.when.0.saturating_add(90) > start.0 && b.when.0 < end)
        || start.next_periodic(weekly_phase(id), MIN_PER_WEEK).0 < end
        || r.wake_at.is_some_and(hits)
        || w.agendas
            .get(&id)
            .is_some_and(|a| a.active.iter().any(|p| hits(p.due))))
}

pub(super) fn depart(w: &World, m: &Manifest, id: u32, at: SimTime) -> Result<Trip, Reason> {
    match m.method {
        Method::Pickup if id != m.buyer => return Err(Reason::Unavailable),
        Method::LocalDelivery if id == m.buyer || id == m.owner => return Err(Reason::Unavailable),
        _ => {}
    }
    if !m.present(w, at) || person(w, id, at).is_none_or(|r| r.city != m.city) {
        return Err(Reason::Address);
    }
    let terms = m.terms();
    if !free(w, id, at, terms.round_trip) {
        return Err(Reason::Busy);
    }
    Ok(Trip {
        order_id: m.order_id,
        resident_id: id,
        start: at.0,
        eta: at.0 + terms.one_way,
        end: at.0 + terms.round_trip,
    })
}

pub(super) fn handover(w: &World, m: &Manifest, trip: Trip, at: SimTime) -> Result<(), Reason> {
    if !m.present(w, at)
        || person(w, trip.resident_id, at)
            .is_none_or(|r| r.city != m.city || r.away_now(at).is_some())
    {
        return Err(Reason::Address);
    }
    if m.method == Method::LocalDelivery && !free(w, m.buyer, at, 1) {
        return Err(Reason::Busy);
    }
    Ok(())
}
