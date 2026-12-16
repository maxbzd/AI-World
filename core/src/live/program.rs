//! Read only. Never expose all viewer IDs, request keys, or removed chat.
use super::*;

#[derive(Default, Debug, PartialEq, Eq, Serialize)]
pub struct Audience {
    pub online: usize,
    pub peak: usize,
    pub unique: usize,
    pub live_minutes: i64,
    pub replay_unique: usize,
    pub replay_minutes: i64,
}

impl Show {
    fn audience(&self, now: i64) -> Audience {
        let mut out = Audience::default();
        let (mut live, mut replay) = (BTreeSet::new(), BTreeSet::new());
        let mut points = BTreeMap::<i64, i64>::new();
        for v in &self.visits {
            if !v.replay && v.from <= now && now < v.until {
                out.online += 1
            }
            let end = v.until.min(now);
            // The current connection is not yet a minute of viewing.
            if end <= v.from {
                continue;
            }
            if v.replay {
                replay.insert(v.viewer);
                out.replay_minutes += end - v.from;
            } else {
                live.insert(v.viewer);
                out.live_minutes += end - v.from;
                *points.entry(v.from).or_default() += 1;
                *points.entry(end).or_default() -= 1;
            }
        }
        let mut current = 0;
        for delta in points.values() {
            current += delta;
            out.peak = out.peak.max(current as usize);
        }
        out.unique = live.len();
        out.replay_unique = replay.len();
        out
    }
    fn card(&self, t: i64) -> Card<'_> {
        let phase = if self.cancelled {
            "cancelled"
        } else if t < self.start {
            "scheduled"
        } else if self.on_air(t) {
            "live"
        } else if self.opened.is_some() {
            "ended"
        } else if t >= self.end {
            "missed"
        } else {
            "ready"
        };
        let visible = self.on_air(t) || self.recorded(t);
        let lines = |v: &Vec<Line>| {
            if visible {
                v.len().saturating_sub(40)
            } else {
                v.len()
            }
        };
        Card {
            show: self.seq,
            host: self.host,
            moderator: self.moderator,
            title: &self.title,
            start: self.start,
            opened: self.opened,
            end: self.end(),
            phase,
            record: self.record && !self.withdrawn,
            available: self.recorded(t),
            audience: self.audience(t),
            scenes: if visible { &self.scenes } else { &[] },
            chat: &self.messages[lines(&self.messages)..],
            clips: if visible {
                &self.clips[self.clips.len().saturating_sub(40)..]
            } else {
                &[]
            },
        }
    }
}

#[derive(Debug, Serialize)]
pub struct Card<'a> {
    pub show: i64,
    pub host: ResidentId,
    pub moderator: Option<ResidentId>,
    pub title: &'a str,
    pub start: i64,
    pub end: i64,
    pub opened: Option<i64>,
    pub phase: &'static str,
    pub record: bool,
    pub available: bool,
    pub audience: Audience,
    scenes: &'a [Line],
    chat: &'a [Line],
    clips: &'a [Highlight],
}

#[derive(Debug, Serialize)]
pub struct Program<'a> {
    pub service_key: &'static str,
    pub now_minute: i64,
    pub revision: i64,
    pub shows: Vec<Card<'a>>,
    pub total: usize,
}
impl World {
    /// Owner's bounded public channel guide, newest announcements first.
    pub fn live_program(&self, scope: &Scope, before: Option<i64>) -> Result<Program<'_>, Reason> {
        let a = &self.live;
        if !a.permits(scope) {
            return Err(Reason::WrongWorld);
        }
        let t = self.now.0;
        let shows = a
            .shows
            .range(..before.unwrap_or(i64::MAX))
            .rev()
            .take(20)
            .map(|(_, s)| s.card(t))
            .collect();
        Ok(Program {
            service_key: "twitch",
            now_minute: t,
            revision: a.revision,
            shows,
            total: a.shows.len(),
        })
    }
}

impl World {
    /// Trusted owner only: a *single* current slot for the chosen resident.
    /// Never return all the attendees in the public channel guide.
    pub fn live_connection(&self, scope: &Scope, who: ResidentId) -> Option<(i64, i64)> {
        if !self.live.permits(scope) || !self.live_participant(who, self.now) {
            return None;
        }
        self.live.slot(who, self.now.0).map(|s| (s.show, s.until))
    }
}
