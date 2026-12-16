use super::*;
use crate::{
    time::MIN_PER_DAY,
    world::{Resident, World},
};
use anyhow::ensure;

const MAX_ID: u64 = (1 << 53) - 1;
const WAKE: i64 = 7 * 60;
const BED: i64 = 23 * 60;
const WORK_START: i64 = 9 * 60;

fn key(s: &str, request: bool) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_.-".contains(&c) || request && c == b':')
}

fn has(owner: &Resident, categories: &[&str], start: i64, end: i64) -> bool {
    owner.items.iter().any(|item| {
        categories.contains(&item.category.as_str())
            && item.bought_at.0 <= start
            && (item.valid_days == 0
                || item.valid_days > 0
                    && item
                        .valid_days
                        .checked_mul(MIN_PER_DAY)
                        .and_then(|m| item.bought_at.0.checked_add(m))
                        .is_some_and(|expiry| expiry >= end))
    })
}

impl Device {
    fn present(self, owner: &Resident, at: i64, end: i64) -> bool {
        has(
            owner,
            match self {
                Self::Phone => &["smartphone"],
                Self::Computer => &["laptop", "desktop_pc"],
            },
            at,
            end,
        )
    }
}

impl World {
    /// A pure preview. No new debit, read, alert or history. The host supplies
    /// active_world, *never* obtain it from the untrusted command itself.
    pub fn attention_check(&self, active_world: &str, req: &Intent) -> Result<(), Reason> {
        if active_world != req.world_id {
            return Err(Reason::WrongWorld);
        }
        self.can_attend(self.now, req)
    }

    pub(crate) fn check_attention_record(
        &self,
        at: SimTime,
        seq: i64,
        r: &Record,
    ) -> anyhow::Result<()> {
        ensure!(
            r.payload_version == 1 && self.attention.revision() == seq - 1,
            "attention: version/seq"
        );
        self.can_attend(at, &r.intent)
            .map_err(|why| anyhow::anyhow!("attention #{seq}: {why:?}"))
    }

    fn can_attend(&self, at: SimTime, req: &Intent) -> Result<(), Reason> {
        let a = &self.attention;
        if !key(&req.world_id, false)
            || !key(&req.request_id, true)
            || req.actor == 0
            || !(1..MAX_ID as i64).contains(&req.expected_revision)
            || !(0..=SimTime::from_ymd(9999, 12, 31).0).contains(&at.0)
        {
            return Err(Reason::Invalid);
        }
        if a.prior(req).is_some() {
            return Err(Reason::RequestConflict);
        }
        if req.expected_revision != a.revision() || req.expected_minute != at.0 {
            return Err(Reason::Stale);
        }
        let actor = req.actor;
        let me = self
            .residents
            .get(&actor)
            .filter(|r| r.alive)
            .ok_or(Reason::Unavailable)?;
        match req.command {
            Command::Preference { daily_minutes, .. } => {
                if i64::from(daily_minutes) > BED - WAKE {
                    return Err(Reason::Invalid);
                }
                if a.occupied(actor, at) {
                    return Err(Reason::Busy);
                }
            }
            Command::Share {
                device,
                guest,
                allow,
            } => {
                if guest == actor || guest == 0 || !self.residents.contains_key(&guest) {
                    return Err(Reason::Invalid);
                }
                if allow && !device.present(me, at.0, at.0 + 1) {
                    return Err(Reason::NoDevice);
                }
                if !allow
                    && a.last_slot(guest, at).is_some_and(|s| {
                        s.active(at)
                            && s.endpoint
                                == (Endpoint {
                                    owner: actor,
                                    device,
                                })
                    })
                {
                    return Err(Reason::DeviceBusy);
                }
            }
            Command::Link {
                device,
                duration_minutes,
                ..
            } => {
                if duration_minutes == 0 {
                    return Err(Reason::Invalid);
                }
                if a.in_use(
                    Endpoint {
                        owner: actor,
                        device,
                    },
                    at,
                ) {
                    return Err(Reason::DeviceBusy);
                }
            }
            Command::Journey {
                start_minute,
                duration_minutes,
                ..
            } => {
                if duration_minutes == 0
                    || start_minute < at.0
                    || start_minute > SimTime::from_ymd(9999, 12, 31).0
                {
                    return Err(Reason::Invalid);
                }
                if a.trips.get(&actor).is_some_and(|j| j.until > at.0)
                    || a.last_slot(actor, at)
                        .is_some_and(|s| s.active(at) && s.end() > start_minute)
                {
                    return Err(Reason::Busy);
                }
            }
            Command::Cancel { task_ref } => {
                if !a
                    .last_slot(actor, at)
                    .is_some_and(|s| s.active(at) && s.task_ref == task_ref)
                {
                    return Err(Reason::NotActive);
                }
            }
            Command::Use {
                app_id,
                endpoint,
                activity,
                duration_minutes,
            } => {
                let delivery = activity == Use::Delivery;
                if !(1..=MAX_ID).contains(&app_id)
                    || delivery != (duration_minutes == 0)
                    || i64::from(duration_minutes) > BED - WAKE
                {
                    return Err(Reason::Invalid);
                }
                let Some(&(true, limit)) = a.preferences.get(&actor) else {
                    return Err(Reason::Declined);
                };
                if me.deployed || me.jail_until.is_some_and(|until| until > at) {
                    return Err(Reason::Unavailable);
                }
                // A zero-minute delivery still requires a valid connection *now*.
                let end = at.0 + i64::from(duration_minutes.max(1));
                self.reachable(me, endpoint, activity, at, end)?;
                if delivery {
                    return Ok(());
                }
                self.free(me, endpoint.device, activity, at, end)?;
                if a.in_use(endpoint, at) {
                    return Err(Reason::DeviceBusy);
                }
                if a.reserved_today(actor, at) + duration_minutes > limit {
                    return Err(Reason::DailyLimit);
                }
            }
        }
        Ok(())
    }

    fn reachable(
        &self,
        me: &Resident,
        key: Endpoint,
        what: Use,
        at: SimTime,
        end: i64,
    ) -> Result<(), Reason> {
        let state = &self.attention;
        let owner = self
            .residents
            .get(&key.owner)
            .filter(|r| r.alive)
            .ok_or(Reason::NoAccess)?;
        if key.owner != me.id
            && (!state.shared.contains(&(key, me.id))
                || me.away_now(at).unwrap_or(&me.city) != owner.away_now(at).unwrap_or(&owner.city))
        {
            return Err(Reason::NoAccess);
        }
        if !key.device.present(owner, at.0, end) {
            return Err(Reason::NoDevice);
        }
        let plan = match key.device {
            Device::Phone => "mobile_plan_month",
            Device::Computer => {
                if owner.away_now(at).is_some() {
                    return Err(Reason::Offline);
                }
                "internet_home_month"
            }
        };
        if !has(owner, &[plan], at.0, end) {
            return Err(Reason::Offline);
        }
        if let Some(&(signal, until)) = state.links.get(&key).filter(|(_, until)| *until > at.0) {
            debug_assert!(until > at.0);
            match signal {
                Signal::Offline => return Err(Reason::Offline),
                Signal::Weak if matches!(what, Use::Call | Use::Video) => {
                    return Err(Reason::WeakSignal);
                }
                _ => {}
            }
        }
        Ok(())
    }

    fn free(
        &self,
        me: &Resident,
        device: Device,
        what: Use,
        at: SimTime,
        end: i64,
    ) -> Result<(), Reason> {
        let id = me.id;
        let minute = at.minute_of_day();
        let stop = minute + (end - at.0);
        if minute < WAKE || stop > BED {
            return Err(Reason::Asleep);
        }
        // Same minutes as life::week. R6 supplies no exact shift start; this
        // experimental rule anchors work at 09:00 and study immediately after.
        let work = me.occupation.as_ref().map_or_else(
            || {
                if at.weekday() < 5 && me.profession.is_some() {
                    480
                } else {
                    0
                }
            },
            |job| job.schedule.minutes(at),
        );
        if work > 0 && minute < WORK_START + work && stop > WORK_START {
            return Err(Reason::Shift);
        }
        if me.studying.is_some()
            && at.weekday() < 5
            && minute < WORK_START + work + 150
            && stop > WORK_START + work
        {
            return Err(Reason::Study);
        }
        if self
            .paths
            .get(&id)
            .and_then(|p| p.booking.as_ref())
            .is_some_and(|b| at.0 < b.when.0.saturating_add(90) && end > b.when.0)
        {
            return Err(Reason::Meeting);
        }
        let a = &self.attention;
        if a.trips.get(&id).is_some_and(|j| {
            at.0 < j.until
                && end > j.from
                && (j.mode == Mode::Driver || device != Device::Phone || what == Use::Call)
        }) {
            return Err(Reason::Travel);
        }
        if a.occupied(id, at) || a.legacy_end.get(&id).is_some_and(|until| *until > at.0) {
            return Err(Reason::Busy);
        }
        Ok(())
    }
}
