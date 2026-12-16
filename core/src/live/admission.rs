use super::*;
use anyhow::ensure;

const EXACT_JSON: i64 = (1 << 53) - 1;
fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
}
fn safe(s: &str, n: usize) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= n
        && !s
            .chars()
            .any(|c| c.is_control() || matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
}

impl World {
    pub(crate) fn check_live_record(
        &self,
        at: SimTime,
        seq: i64,
        record: &Record,
    ) -> anyhow::Result<()> {
        ensure!(
            record.payload_version == 1 && seq == self.live.revision + 1,
            "live: version/sequence mismatch"
        );
        let req = &record.intent;
        let scope = Scope {
            world_id: req.world_id.clone(),
            app_id: req.app_id,
        };
        self.check_live(&scope, at, req)
            .map_err(|e| anyhow::anyhow!("live #{seq}: {e:?}"))?;
        Ok(())
    }

    pub fn live_participant(&self, who: ResidentId, t: SimTime) -> bool {
        self.residents.get(&who).is_some_and(|r| {
            r.alive
                && !r.real
                && !r.deployed
                && r.jail_until.is_none_or(|u| u <= t)
                && r.age(t) >= 18
        })
    }

    /// R6 provides duration, not a wall-clock shift. Use the same local
    /// convention as #95. This base-only gate does NOT invent a device.
    fn live_free(&self, id: ResidentId, now: SimTime, until: i64) -> Result<(), Reason> {
        use Reason::*;
        let me = &self.residents[&id];
        let start = now.minute_of_day();
        let stop = start + (until - now.0);
        if start < 7 * 60 || stop > 23 * 60 {
            return Err(Asleep);
        }
        let work = me.occupation.as_ref().map_or_else(
            || {
                if now.weekday() < 5 && me.profession.is_some() {
                    480
                } else {
                    0
                }
            },
            |job| job.schedule.minutes(now),
        );
        if work > 0 && start < 540 + work && stop > 540 {
            return Err(Shift);
        }
        if me.studying.is_some()
            && now.weekday() < 5
            && start < 540 + work + 150
            && stop > 540 + work
        {
            return Err(Study);
        }
        if self.live.occupied(id, now)
            || self
                .live
                .legacy_end
                .get(&id)
                .is_some_and(|end| *end > now.0)
            || self
                .paths
                .get(&id)
                .and_then(|p| p.booking.as_ref())
                .is_some_and(|b| now.0 < b.when.0.saturating_add(90) && until > b.when.0)
        {
            return Err(Busy);
        }
        Ok(())
    }

    pub(crate) fn check_live(
        &self,
        scope: &Scope,
        now: SimTime,
        r: &Intent,
    ) -> Result<(Reason, u16), Reason> {
        use Command::*;
        use Reason::*;
        let a = &self.live;
        let t = now.0;
        let actor = r.actor;
        if !a.permits(scope) || scope.world_id != r.world_id || scope.app_id != r.app_id {
            return Err(WrongWorld);
        }
        let last = SimTime::from_ymd(9999, 12, 31).0;
        if !key(&r.world_id)
            || !key(&r.request_id)
            || !(1..=EXACT_JSON as u64).contains(&r.app_id)
            || !(1..EXACT_JSON).contains(&r.expected_revision)
            || !(0..=last).contains(&t)
        {
            return Err(Invalid);
        }
        if a.prior(&r.request_id).is_some() {
            return Err(RequestConflict);
        }
        if t < a.last_event || r.expected_revision != a.revision || r.expected_minute != t {
            return Err(Stale);
        }
        if !self.live_participant(actor, now) {
            return Err(NoAccess);
        }
        let get = |id: &i64| a.shows.get(id).ok_or(NoAccess);
        let owner = |s: &Show| {
            if s.host == actor {
                Ok(())
            } else {
                Err(NoAccess)
            }
        };
        let live = |id: &i64| {
            let s = get(id)?;
            if !s.on_air(t) {
                return Err(Offline);
            }
            Ok(s)
        };
        let joined = |show: i64| {
            a.slot(actor, t)
                .filter(|slot| slot.show == show)
                .ok_or(NoAccess)
        };
        let input = || {
            if a.last_input.get(&actor) == Some(&t) {
                Err(SlowMode)
            } else {
                Ok(())
            }
        };
        match r.command {
            Schedule {
                ref title,
                start,
                minutes,
                moderator,
                ..
            } => {
                if !safe(title, 100)
                    || !(2..=180).contains(&minutes)
                    || start < t
                    || start > t + 30 * 1440
                    || start > last - i64::from(minutes)
                {
                    return Err(Invalid);
                }
                if moderator.is_some_and(|m| m == actor || !self.live_participant(m, now)) {
                    return Err(NoAccess);
                }
                if a.shows.values().any(|s| {
                    s.host == actor
                        && !s.cancelled
                        && s.start < start + i64::from(minutes)
                        && start < s.end()
                }) {
                    return Err(Busy);
                }
                Ok((Scheduled, 0))
            }
            Cancel { show } => {
                let s = get(&show)?;
                owner(s)?;
                if s.cancelled || s.opened.is_some() || t >= s.end {
                    return Err(Offline);
                }
                Ok((Cancelled, 0))
            }
            Start { show } => {
                let s = get(&show)?;
                owner(s)?;
                if s.cancelled || s.opened.is_some() || t < s.start || t >= s.end {
                    return Err(Offline);
                }
                self.live_free(actor, now, s.end)?;
                Ok((OnAir, (s.end - t) as u16))
            }
            Stop { show } => {
                owner(live(&show)?)?;
                Ok((Ended, 0))
            }
            Watch { show, minutes } | Replay { show, minutes } => {
                let s = get(&show)?;
                if s.host == actor {
                    return Err(NoAccess);
                }
                let replay = matches!(r.command, Replay { .. });
                let available = if replay {
                    if !s.recorded(t) {
                        return Err(NoRecording);
                    }
                    s.end() - s.opened.unwrap()
                } else {
                    live(&show)?.end() - t
                };
                if minutes == 0 || i64::from(minutes) > available || t + i64::from(minutes) > last {
                    return Err(Invalid);
                }
                self.live_free(actor, now, t + i64::from(minutes))?;
                Ok((Reserved, minutes))
            }
            Leave { show } => {
                let slot = joined(show)?;
                if slot.visit.is_none() {
                    return Err(NoAccess);
                }
                Ok((Left, 0))
            }
            Transfer { show, to } => {
                let source = live(&show)?;
                let dest = live(&to)?;
                if joined(show)?.visit.is_none() || source.host == dest.host || dest.host == actor {
                    return Err(NoAccess);
                }
                Ok((Switched, 0))
            }
            Chat { show, ref text } => {
                let s = live(&show)?;
                let present = joined(show)?;
                if !safe(text, 160) {
                    return Err(Invalid);
                }
                if s.muted.contains(&actor) {
                    return Err(NoAccess);
                }
                if present.from == t {
                    return Err(Unseen);
                }
                input()?;
                Ok((Posted, 0))
            }
            Moderate { show, message } => {
                let s = live(&show)?;
                let present = joined(show)?;
                if s.host != actor && (s.moderator != Some(actor) || s.muted.contains(&actor)) {
                    return Err(NoAccess);
                }
                if !s
                    .messages
                    .iter()
                    .any(|m| m.seq == message && m.author != actor)
                {
                    return Err(NoAccess);
                }
                if present.from == t {
                    return Err(Unseen);
                }
                input()?;
                Ok((Removed, 0))
            }
            Clip { show, scene } => {
                let s = live(&show)?;
                let slot = joined(show)?;
                if !s.record || s.muted.contains(&actor) {
                    return Err(NoAccess);
                }
                if !s
                    .scenes
                    .iter()
                    .any(|x| x.seq == scene && x.minute >= slot.from && x.minute < t)
                {
                    return Err(Unseen);
                }
                if s.clips
                    .iter()
                    .any(|x| x.editor == actor && x.scene == scene)
                {
                    return Err(Invalid);
                }
                input()?;
                Ok((Clipped, 0))
            }
            Withdraw { show } => {
                let s = get(&show)?;
                owner(s)?;
                if !s.recorded(t) {
                    return Err(NoRecording);
                }
                Ok((Withdrawn, 0))
            }
        }
    }
}
