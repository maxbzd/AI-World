use super::*;
use crate::{events::Event, life::Change, model::Delta, time::MIN_PER_DAY};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug)]
pub(super) struct Trip {
    pub from: i64,
    pub until: i64,
    pub mode: Mode,
}

/// A fold, not a second log. Only request keys and their seq survive forever
/// for exact-once confirmation. Request content lives solely in Store.events.
#[derive(Clone, Debug, Default)]
pub struct Timeline {
    revision: i64,
    fingerprint: u64,
    seen: BTreeMap<String, BTreeMap<String, i64>>,
    pub(super) preferences: BTreeMap<ResidentId, (bool, u16)>,
    pub(super) shared: BTreeSet<(Endpoint, ResidentId)>,
    pub(super) trips: BTreeMap<ResidentId, Trip>,
    pub(super) links: BTreeMap<Endpoint, (Signal, i64)>,
    pub(super) legacy_end: BTreeMap<ResidentId, i64>,
    spent: BTreeMap<ResidentId, (i64, u16)>,
    latest: BTreeMap<ResidentId, Slot>,
    users: BTreeMap<Endpoint, ResidentId>,
}

impl Timeline {
    pub(crate) fn from_draft_header(revision: i64) -> Self {
        Self {
            revision,
            ..Self::default()
        }
    }

    pub fn revision(&self) -> i64 {
        self.revision
    }

    pub fn reserved_today(&self, actor: ResidentId, now: SimTime) -> u16 {
        self.spent
            .get(&actor)
            .filter(|(d, _)| *d == now.0.div_euclid(MIN_PER_DAY))
            .map_or(0, |(_, value)| *value)
    }

    /// Only for the owning host. Never use this as an access decision.
    pub fn last_slot(&self, actor: ResidentId, now: SimTime) -> Option<Slot> {
        let mut slot = *self.latest.get(&actor)?;
        if slot.state == State::Active && now.0 >= slot.end() {
            slot.state = State::Finished;
        }
        Some(slot)
    }

    pub fn occupied(&self, actor: ResidentId, at: SimTime) -> bool {
        self.latest.get(&actor).is_some_and(|s| s.active(at))
    }

    pub(super) fn in_use(&self, key: Endpoint, at: SimTime) -> bool {
        self.users
            .get(&key)
            .and_then(|id| self.latest.get(id))
            .is_some_and(|s| s.endpoint == key && s.active(at))
    }

    pub(crate) fn prior(&self, cmd: &Intent) -> Option<i64> {
        self.seen.get(&cmd.world_id)?.get(&cmd.request_id).copied()
    }

    fn block_until(&mut self, id: ResidentId, end: i64) {
        self.legacy_end
            .entry(id)
            .and_modify(|t| *t = (*t).max(end))
            .or_insert(end);
    }

    /// Keep one conservative R6 watermark per person, including ordinary
    /// resolutions made *before* opt-in. Never leak contents of future steps.
    pub(crate) fn observe(&mut self, at: SimTime, event: &Event) {
        self.revision += 1;
        match event {
            Event::ActionResolved { id, actions, .. } => {
                let end = actions
                    .iter()
                    .fold(at.0, |t, a| t.saturating_add(a.minutes.max(0)));
                if end > at.0 {
                    self.block_until(*id, end);
                }
            }
            Event::Effects { effects, .. } => {
                for (who, d) in effects {
                    if let Delta::Life { record } = d
                        && matches!(record.as_ref(), Change::Calendar { attended: true, .. })
                    {
                        self.block_until(*who, at.0.saturating_add(90));
                    }
                }
            }
            Event::Attention { record } => self.apply(at, &record.intent),
            _ => {}
        }
    }

    pub(crate) fn digest(&self, base: u64) -> u64 {
        if self.seen.is_empty() {
            base
        } else {
            crate::rng::mix(base, self.fingerprint)
        }
    }

    /// A stop must not be vetoed because the resource is occupied. Retract
    /// only the unused suffix, including when a borrower is the current user.
    pub(crate) fn interrupted(&self, at: SimTime, req: &Intent) -> Option<Slot> {
        let actor = req.actor;
        let slot = match req.command {
            Command::Cancel { .. } | Command::Preference { willing: false, .. } => {
                self.last_slot(actor, at)?
            }
            Command::Share {
                device,
                guest,
                allow: false,
            } => {
                let s = self.last_slot(guest, at)?;
                if s.endpoint
                    != (Endpoint {
                        owner: actor,
                        device,
                    })
                {
                    return None;
                }
                s
            }
            Command::Link { device, signal, .. } => {
                let key = Endpoint {
                    owner: actor,
                    device,
                };
                let s = self.last_slot(*self.users.get(&key)?, at)?;
                if s.endpoint != key
                    || signal == Signal::Good
                    || signal == Signal::Weak && !matches!(s.activity, Use::Call | Use::Video)
                {
                    return None;
                }
                s
            }
            _ => return None,
        };
        slot.active(at).then_some(slot)
    }

    fn apply(&mut self, at: SimTime, req: &Intent) {
        let bytes = serde_json::to_vec(req).expect("typed intent serializes");
        self.fingerprint = crate::rng::mix(self.fingerprint, crate::rng::fnv1a(&bytes));
        if let Some(mut slot) = self.interrupted(at, req) {
            let remaining = (slot.end() - at.0) as u16;
            slot.duration_minutes -= remaining;
            slot.state = State::Cancelled;
            self.spent
                .get_mut(&slot.resident_id)
                .expect("active slot has a debit")
                .1 -= remaining;
            self.latest.insert(slot.resident_id, slot);
        }
        let actor = req.actor;
        self.seen
            .entry(req.world_id.clone())
            .or_default()
            .insert(req.request_id.clone(), self.revision);
        match req.command {
            Command::Preference {
                willing,
                daily_minutes,
            } => {
                self.preferences.insert(actor, (willing, daily_minutes));
            }
            Command::Share {
                device,
                guest,
                allow,
            } => {
                let key = (
                    Endpoint {
                        owner: actor,
                        device,
                    },
                    guest,
                );
                if allow {
                    self.shared.insert(key);
                } else {
                    self.shared.remove(&key);
                }
            }
            Command::Journey {
                start_minute,
                duration_minutes,
                mode,
            } => {
                self.trips.insert(
                    actor,
                    Trip {
                        from: start_minute,
                        until: start_minute + i64::from(duration_minutes),
                        mode,
                    },
                );
            }
            Command::Link {
                device,
                signal,
                duration_minutes,
            } => {
                self.links.insert(
                    Endpoint {
                        owner: actor,
                        device,
                    },
                    (signal, at.0 + i64::from(duration_minutes)),
                );
            }
            Command::Use {
                activity: Use::Delivery,
                ..
            } => {}
            Command::Use {
                app_id,
                endpoint,
                duration_minutes,
                activity,
            } => {
                let spent = self.reserved_today(actor, at) + duration_minutes;
                self.spent
                    .insert(actor, (at.0.div_euclid(MIN_PER_DAY), spent));
                self.latest.insert(
                    actor,
                    Slot {
                        resident_id: actor,
                        start_minute: at.0,
                        duration_minutes,
                        task_ref: self.revision,
                        app_id,
                        endpoint,
                        activity,
                        state: State::Active,
                    },
                );
                self.users.insert(endpoint, actor);
            }
            Command::Cancel { .. } => {}
        }
    }
}
