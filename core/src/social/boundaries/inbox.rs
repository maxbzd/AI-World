//! Inbound event references, not a second journal. One ordered delivery
//! per authoritative seq. Empty/disabled boxes have no stored excerpts.
use super::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NoticeKind {
    Like,
    Comment,
    Reply,
    Repost,
    Quote,
    Share,
    Mention,
    Invite,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Window {
    Sleep,
    Work,
    Free,
}
/// Computed by the host from a checked #83 event, never by a client.
/// Recipient and post come from the current parent, not from display text.
#[derive(Debug, Clone, Copy)]
pub struct Pulse {
    pub event_id: Id,
    pub at_minute: i64,
    pub actor_account_id: Id,
    pub target_account_id: Id,
    pub post_id: PostId,
    pub kind: NoticeKind,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Notice {
    pub ticket: Id,
    pub kind: NoticeKind,
    pub target_kind: Target,
    pub target_id: Id,
    pub count: usize,
    pub last_minute: i64,
}
type Key = (NoticeKind, Id);
#[derive(Debug, Clone, Default)]
struct Bucket {
    live: Map<Id, (Id, i64)>, // event -> (sender, minute)
    until: Option<i64>,
}
#[derive(Debug, Clone, Default)]
pub(super) struct Index {
    last: Id,
    boxes: Map<Id, Map<Key, Bucket>>,
    positions: Map<Id, (Id, Key)>,
}
impl Index {
    pub(super) fn enabled(&self, who: Id) -> bool {
        self.boxes.contains_key(&who)
    }
    pub(super) fn enable(&mut self, who: Id, on: bool) {
        if on {
            self.boxes.entry(who).or_default();
        } else if let Some(old) = self.boxes.remove(&who) {
            for b in old.values() {
                for k in b.live.keys() {
                    self.positions.remove(k);
                }
            }
        }
    }
    pub(super) fn clear(&mut self, who: Id, kind: NoticeKind, target: Id) {
        if let Some(b) = self
            .boxes
            .get_mut(&who)
            .and_then(|v| v.remove(&(kind, target)))
        {
            for k in b.live.keys() {
                self.positions.remove(k);
            }
        }
    }
    pub(super) fn add(
        &mut self,
        who: Id,
        kind: NoticeKind,
        target: Id,
        from: Id,
        seq: Id,
        minute: i64,
    ) {
        if seq <= self.last || !id(seq) {
            return;
        }
        self.last = seq;
        if who == from || !id(from) || !id(target) {
            return;
        }
        if let Some(b) = self.boxes.get_mut(&who) {
            if kind == NoticeKind::Invite {
                // a new invitation supersedes any old one
                if let Some(old) = b.remove(&(kind, target)) {
                    for k in old.live.keys() {
                        self.positions.remove(k);
                    }
                }
            }
            b.entry((kind, target))
                .or_default()
                .live
                .insert(seq, (from, minute));
            self.positions.insert(seq, (who, (kind, target)));
        }
    }
    pub(super) fn act(&mut self, who: Id, ticket: Id, until: Option<i64>) {
        let (_, key) = self.positions[&ticket];
        if until.is_some() {
            self.boxes
                .get_mut(&who)
                .unwrap()
                .get_mut(&key)
                .unwrap()
                .until = until;
        } else {
            self.clear(who, key.0, key.1);
        }
    }
}
impl State {
    pub fn listening(&self, who: Id) -> bool {
        self.inbox.enabled(who)
    }
    pub fn notify(&mut self, p: Pulse) {
        if !matches!(p.kind, NoticeKind::Invite | NoticeKind::Mention) {
            self.inbox.add(
                p.target_account_id,
                p.kind,
                p.post_id.into(),
                p.actor_account_id,
                p.event_id,
                p.at_minute,
            );
        }
    }
    pub fn retract(&mut self, event: Id) {
        if let Some((who, key)) = self.inbox.positions.remove(&event) {
            let b = self.inbox.boxes.get_mut(&who).unwrap();
            let item = b.get_mut(&key).unwrap();
            item.live.remove(&event);
            if item.live.is_empty() {
                b.remove(&key);
            }
        }
    }
    fn notice(&self, g: &impl Gate, who: Id, key: Key, b: &Bucket) -> Option<Notice> {
        if !self.matches_world(g.world_id()) {
            return None;
        }
        let (kind, target) = key;
        let app = g.personal_app(who)?;
        if b.until.is_some_and(|t| t > g.now()) {
            return None;
        }
        let invited = if kind == NoticeKind::Invite {
            Some(self.groups.get(&target)?.invited(g, who)?)
        } else {
            None
        };
        let link = Link {
            world_id: g.world_id().into(),
            app_id: app,
            post_id: target as PostId,
        };
        if invited.is_none() {
            self.open(g, Some(who), &link)?;
        }
        let mut ticket = 0;
        let mut count = 0;
        let mut last = 0;
        for (&seq, &(sender, t)) in &b.live {
            if t > g.now()
                || g.personal_app(sender) != Some(app)
                || !g.reachable(who, sender)
                || !g.reachable(sender, who)
            {
                continue;
            }
            if let Some(active) = invited {
                if active != seq {
                    continue;
                }
            } else if self.open(g, Some(sender), &link).is_none() {
                continue;
            }
            ticket = seq;
            last = last.max(t);
            count += 1;
        }
        (count > 0).then_some(Notice {
            ticket,
            kind,
            target_kind: if invited.is_some() {
                Target::Group
            } else {
                Target::Post
            },
            target_id: target,
            count,
            last_minute: last,
        })
    }
    pub(super) fn ticket(&self, g: &impl Gate, who: Id, seq: Id) -> Option<Notice> {
        let &(owner, key) = self.inbox.positions.get(&seq)?;
        if owner != who {
            return None;
        }
        self.notice(g, who, key, self.inbox.boxes.get(&who)?.get(&key)?)
            .filter(|n| n.ticket == seq)
    }
    /// Personal projection for the authenticated host. No private data in
    /// public feeds, no automatic read receipt or action on opening an inbox.
    pub fn notices(&self, g: &impl Gate, who: Id, before: Option<Id>) -> Vec<Notice> {
        let Some(inbox) = self.inbox.boxes.get(&who) else {
            return vec![];
        };
        let mut out: Map<Id, Notice> = Map::new();
        for (&key, b) in inbox {
            if let Some(n) = self.notice(g, who, key, b)
                && before.is_none_or(|i| n.ticket < i)
            {
                out.insert(n.ticket, n);
                if out.len() > PAGE {
                    out.pop_first();
                }
            }
        }
        out.into_values().rev().collect()
    }
    /// The scheduler may offer one suggestion only in an existing free slot.
    /// A reply, ignore or mute is a separate, newly validated command.
    pub fn suggest(&self, g: &impl Gate, who: Id, window: Window) -> Option<Notice> {
        if window != Window::Free {
            return None;
        }
        self.notices(g, who, None).into_iter().next()
    }
}
