//! Opt-in public performances on the R6 clock. No player logins, private
//! messages or network calls. Only a trusted local world owner may intervene.
use crate::{events::Event, model::ResidentId, time::SimTime, world::World};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

mod admission;
mod program;

pub use program::{Audience, Program};

/// Provided by the world host, never obtained from an incoming request.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Scope {
    pub world_id: String,
    pub app_id: u64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Intent {
    pub world_id: String,
    pub app_id: u64,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub actor: ResidentId,
    pub command: Command,
}

/// All references are SQLite event seqs. A channel belongs to its existing
/// resident. No pseudo-account IDs or implied cross-platform permissions.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Command {
    Schedule {
        title: String,
        start: i64,
        minutes: u16,
        moderator: Option<ResidentId>,
        record: bool,
    },
    Cancel {
        show: i64,
    },
    Start {
        show: i64,
    },
    Stop {
        show: i64,
    },
    Watch {
        show: i64,
        minutes: u16,
    },
    Leave {
        show: i64,
    },
    Transfer {
        show: i64,
        to: i64,
    },
    Chat {
        show: i64,
        text: String,
    },
    Moderate {
        show: i64,
        message: i64,
    },
    Clip {
        show: i64,
        scene: i64,
    },
    Replay {
        show: i64,
        minutes: u16,
    },
    Withdraw {
        show: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub(crate) payload_version: u8,
    pub(crate) intent: Intent,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Scheduled,
    Cancelled,
    OnAir,
    Ended,
    Reserved,
    Left,
    Switched,
    Posted,
    Removed,
    Clipped,
    Withdrawn,
    Duplicate,
    RequestConflict,
    WrongWorld,
    Stale,
    Invalid,
    NoAccess,
    Shift,
    Study,
    Asleep,
    Busy,
    Offline,
    NoRecording,
    Unseen,
    SlowMode,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Reply {
    pub accepted: bool,
    pub reason: Reason,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    /// Newly reserved, not evidence of minutes already viewed.
    pub cost_minutes: u16,
    pub amount_minor: i64,
}
impl Reply {
    pub(crate) fn denied(revision: i64, reason: Reason) -> Self {
        Self {
            accepted: false,
            reason,
            revision,
            event_refs: vec![],
            cost_minutes: 0,
            amount_minor: 0,
        }
    }
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
struct Line {
    seq: i64,
    minute: i64,
    author: ResidentId,
    text: String,
}
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
struct Highlight {
    seq: i64,
    minute: i64,
    editor: ResidentId,
    scene: i64,
}
#[derive(Clone, Debug, Serialize)]
struct Visit {
    seq: i64,
    viewer: ResidentId,
    from: i64,
    until: i64,
    replay: bool,
}
#[derive(Clone, Debug)]
struct Show {
    seq: i64,
    host: ResidentId,
    moderator: Option<ResidentId>,
    title: String,
    start: i64,
    end: i64,
    record: bool,
    cancelled: bool,
    opened: Option<i64>,
    stop: Option<i64>,
    withdrawn: bool,
    visits: Vec<Visit>,
    messages: Vec<Line>,
    scenes: Vec<Line>,
    clips: Vec<Highlight>,
    muted: BTreeSet<ResidentId>,
}
impl Show {
    fn end(&self) -> i64 {
        self.stop.unwrap_or(self.end)
    }
    fn on_air(&self, t: i64) -> bool {
        self.opened.is_some_and(|x| x <= t) && t < self.end()
    }
    fn recorded(&self, t: i64) -> bool {
        self.record
            && !self.withdrawn
            && self.opened.is_some_and(|x| x < self.end())
            && t >= self.end()
    }
}

#[derive(Clone, Copy, Debug)]
struct Slot {
    show: i64,
    from: i64,
    until: i64,
    visit: Option<usize>,
}

/// A fold of Store.events, not a second journal. Only the event reference
/// survives in the retry index. Unused worlds retain their original digest.
#[derive(Clone, Debug, Default)]
pub struct Ledger {
    pub(crate) revision: i64,
    fingerprint: u64,
    last_event: i64,
    participants: BTreeSet<ResidentId>,
    scope: Option<Scope>,
    requests: BTreeMap<String, i64>,
    shows: BTreeMap<i64, Show>,
    slots: BTreeMap<ResidentId, Slot>,
    last_input: BTreeMap<ResidentId, i64>,
    legacy_end: BTreeMap<ResidentId, i64>,
}
impl Ledger {
    pub fn revision(&self) -> i64 {
        self.revision
    }
    pub(crate) fn permits(&self, scope: &Scope) -> bool {
        self.scope.as_ref().is_none_or(|x| x == scope)
    }
    pub(crate) fn prior(&self, request: &str) -> Option<i64> {
        self.requests.get(request).copied()
    }
    pub(crate) fn digest(&self, original: u64) -> u64 {
        if self.scope.is_none() {
            original
        } else {
            crate::rng::mix(original, self.fingerprint)
        }
    }
    fn slot(&self, id: ResidentId, t: i64) -> Option<Slot> {
        self.slots
            .get(&id)
            .copied()
            .filter(|s| s.from <= t && t < s.until)
    }
    pub(crate) fn has_slot(&self, id: ResidentId) -> bool {
        self.participants.contains(&id)
    }
    pub fn occupied(&self, id: ResidentId, t: SimTime) -> bool {
        self.slot(id, t.0).is_some()
    }

    // Called by World::apply only after validation. Death or revocation
    // releases the unused suffix; it never adds viewing time.
    pub(crate) fn observe(&mut self, at: SimTime, event: &Event) {
        self.revision += 1;
        match event {
            Event::Live { record } => self.apply(&record.intent),
            Event::Died { id, .. } => self.interrupt(*id, at.0),
            Event::ActionResolved { id, actions, .. } => {
                let until = actions
                    .iter()
                    .fold(at.0, |end, a| end.saturating_add(a.minutes.max(0)));
                if until > at.0 {
                    self.block(*id, until);
                }
            }
            Event::Effects { effects, .. } => {
                for (id, d) in effects {
                    if let crate::model::Delta::Life { record } = d
                        && matches!(
                            record.as_ref(),
                            crate::life::Change::Calendar { attended: true, .. }
                        )
                    {
                        self.block(*id, at.0.saturating_add(90));
                    }
                }
            }
            _ => {}
        }
    }

    fn block(&mut self, id: ResidentId, until: i64) {
        let watermark = self.legacy_end.entry(id).or_default();
        *watermark = (*watermark).max(until);
    }
    fn arrive(&mut self, viewer: ResidentId, show: i64, from: i64, until: i64, replay: bool) {
        self.participants.insert(viewer);
        let visits = &mut self.shows.get_mut(&show).unwrap().visits;
        let index = visits.len();
        visits.push(Visit {
            seq: self.revision,
            viewer,
            from,
            until,
            replay,
        });
        self.slots.insert(
            viewer,
            Slot {
                show,
                from,
                until,
                visit: Some(index),
            },
        );
    }
    pub(crate) fn interrupt(&mut self, actor: ResidentId, t: i64) {
        let Some(slot) = self.slot(actor, t) else {
            return;
        };
        if let Some(i) = slot.visit {
            self.shows.get_mut(&slot.show).unwrap().visits[i].until = t;
            self.slots.remove(&actor);
        } else {
            self.finish(slot.show, t, false);
        }
    }
    fn finish(&mut self, show: i64, t: i64, withdraw: bool) {
        let s = self.shows.get_mut(&show).unwrap();
        if withdraw {
            s.withdrawn = true;
        } else {
            s.stop = Some(t);
        }
        for v in &mut s.visits {
            v.until = v.until.min(t);
        }
        self.slots.retain(|_, slot| slot.show != show);
    }

    fn apply(&mut self, r: &Intent) {
        use Command::*;
        let seq = self.revision;
        let actor = r.actor;
        let t = r.expected_minute;
        self.last_event = t;
        self.scope.get_or_insert_with(|| Scope {
            world_id: r.world_id.clone(),
            app_id: r.app_id,
        });
        self.requests.insert(r.request_id.clone(), seq);
        self.fingerprint = crate::rng::mix(
            self.fingerprint,
            crate::rng::fnv1a(&serde_json::to_vec(r).expect("typed intent")),
        );
        match r.command {
            Schedule {
                ref title,
                start,
                minutes,
                moderator,
                record,
            } => {
                self.shows.insert(
                    seq,
                    Show {
                        seq,
                        host: actor,
                        moderator,
                        title: title.clone(),
                        start,
                        end: start + i64::from(minutes),
                        record,
                        cancelled: false,
                        opened: None,
                        stop: None,
                        withdrawn: false,
                        visits: vec![],
                        messages: vec![],
                        scenes: vec![],
                        clips: vec![],
                        muted: BTreeSet::new(),
                    },
                );
            }
            Cancel { show } => self.shows.get_mut(&show).unwrap().cancelled = true,
            Start { show } => {
                let s = self.shows.get_mut(&show).unwrap();
                self.participants.insert(actor);
                s.opened = Some(t);
                s.scenes.push(Line {
                    seq,
                    minute: t,
                    author: actor,
                    text: s.title.clone(),
                });
                self.slots.insert(
                    actor,
                    Slot {
                        show,
                        from: t,
                        until: s.end,
                        visit: None,
                    },
                );
            }
            Stop { show } => self.finish(show, t, false),
            Withdraw { show } => self.finish(show, t, true),
            Watch { show, minutes } | Replay { show, minutes } => {
                self.arrive(
                    actor,
                    show,
                    t,
                    t + i64::from(minutes),
                    matches!(r.command, Replay { .. }),
                );
            }
            Leave { .. } => self.interrupt(actor, t),
            Transfer { to, .. } => {
                let until = self.slots[&actor].until.min(self.shows[&to].end());
                self.interrupt(actor, t);
                self.arrive(actor, to, t, until, false);
            }
            Chat { show, ref text } => {
                let s = self.shows.get_mut(&show).unwrap();
                let line = Line {
                    seq,
                    minute: t,
                    author: actor,
                    text: text.clone(),
                };
                if actor == s.host {
                    s.scenes.push(line);
                } else {
                    s.messages.push(line);
                }
                self.last_input.insert(actor, t);
            }
            Moderate { show, message } => {
                let s = self.shows.get_mut(&show).unwrap();
                let index = s.messages.iter().position(|m| m.seq == message).unwrap();
                let removed = s.messages.remove(index);
                s.muted.insert(removed.author);
                self.last_input.insert(actor, t);
            }
            Clip { show, scene } => {
                self.shows.get_mut(&show).unwrap().clips.push(Highlight {
                    seq,
                    minute: t,
                    editor: actor,
                    scene,
                });
                self.last_input.insert(actor, t);
            }
        }
    }
}
