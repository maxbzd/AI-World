//! #136. One shared case per board; profiles and shots are references.
//! Only the trusted host chooses a perspective. Nothing here contacts a service.
mod catalog;
mod journal;
mod view;

use crate::{time::SimTime, world::World};
pub use journal::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const MAX_STEPS: usize = 16_384;
const MAX_BOARDS: usize = 128;
const MAX_ART: usize = 64;
const MAX_BLOCKS: usize = 6;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Source {
    // Drawing ID = sequence of the author's Draw event. A native R6 work
    // uses its ID within this resident; the host selects the actual world.
    Tile { id: i64 },
    Work { id: u32 },
    Document { id: i64, version: u32 },
    Page { site: u64, id: u64, version: u64 },
}
impl Source {
    // Two editions of one asset are not two works.
    fn same_asset(self, other: Self) -> bool {
        match (self, other) {
            (Self::Document { id: a, .. }, Self::Document { id: b, .. }) => a == b,
            (Self::Page { site: a, id: i, .. }, Self::Page { site: b, id: j, .. }) => {
                a == b && i == j
            }
            _ => self == other,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Role {
    Illustrator,
    Layout,
    Author,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Layout {
    Column,
    Grid,
    Lead,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Draw {
        title: String,
        pixels: String,
    },
    Make {
        title: String,
        role: Role,
        contact: bool,
        source: Source,
        partner: Option<u32>,
        layout: Layout,
    },
    Join {
        board: i64,
        source: Source,
        role: Role,
        contact: bool,
    },
    Add {
        board: i64,
        source: Source,
    },
    Arrange {
        board: i64,
        layout: Layout,
    },
    Publish {
        board: i64,
    },
    Withdraw {
        board: i64,
    },
    // Pick one's own exact block for a separate Dribbble preview.
    Shot {
        board: i64,
        source: Option<Source>,
    },
    Invite {
        board: i64,
        recipient: u32,
    },
    Answer {
        invitation: i64,
        accept: bool,
    },
    Cancel {
        invitation: i64,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub actor: u32,
    pub action: Action,
}
#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    request: Request,
}

#[derive(Clone, Debug, Serialize)]
struct Art {
    author: u32,
    title: String,
    pixels: String,
}
#[derive(Clone, Copy, Debug, Serialize)]
struct Credit {
    role: Role,
    contact: bool,
    shot: Option<Source>,
}
#[derive(Clone, Copy, Debug, Serialize)]
struct Block {
    author: u32,
    source: Source,
}
#[derive(Clone, Debug, Serialize)]
struct Board {
    title: String,
    owner: u32,
    partner: Option<u32>,
    members: BTreeMap<u32, Credit>,
    blocks: Vec<Block>,
    layout: Layout,
    release: Option<i64>,
    retired: bool,
}
impl Board {
    fn ready(&self) -> bool {
        self.partner.is_none_or(|p| self.members.contains_key(&p))
    }
    fn party(&self, actor: u32) -> bool {
        actor == self.owner || self.partner == Some(actor)
    }
    fn draft(&self) -> bool {
        self.release.is_none() && !self.retired
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
enum Reply {
    Waiting,
    Interested,
    Declined,
    Cancelled,
}
#[derive(Clone, Debug, Serialize)]
struct Letter {
    board: i64,
    from: u32,
    to: u32,
    status: Reply,
}

#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Studio {
    scope: Option<String>,
    last_minute: i64,
    requests: BTreeMap<String, i64>,
    art: BTreeMap<i64, Art>,
    boards: BTreeMap<i64, Board>,
    invitations: BTreeMap<i64, Letter>,
}

fn eligible(w: &World, actor: u32, at: SimTime) -> bool {
    w.residents
        .get(&actor)
        .is_some_and(|r| r.alive && !r.real && r.age(at) >= 18)
}
fn active(w: &World, actor: u32, at: SimTime) -> bool {
    eligible(w, actor, at)
        && w.residents
            .get(&actor)
            .is_some_and(|r| !r.deployed && r.jail_until.is_none_or(|t| t <= at))
}
fn key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
}
fn label(s: &str) -> bool {
    !s.trim().is_empty()
        && s.chars().count() <= 64
        && !s.chars().any(|c| {
            c.is_control() || matches!(c,'\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}

#[derive(Clone, Debug, Serialize)]
struct Material {
    source: Source,
    author: u32,
    title: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pixels: Option<String>,
}

impl Studio {
    pub(crate) fn is_empty(&self) -> bool {
        self.scope.is_none()
    }
    fn permits(&self, scope: &str) -> bool {
        key(scope) && self.scope.as_deref().is_none_or(|s| s == scope)
    }
    fn occupied(&self, actor: u32, source: Source) -> bool {
        self.boards.values().any(|b| {
            !b.retired
                && b.blocks
                    .iter()
                    .any(|block| block.author == actor && block.source.same_asset(source))
        })
    }
    fn available(&self, w: &World, scope: &str, board: &Board, at: SimTime) -> bool {
        !board.retired
            && board
                .blocks
                .iter()
                .all(|x| resolve(w, scope, x.author, x.source, at).is_some())
    }
}

// Never take authorship from the title, role, board owner or client.
fn resolve(w: &World, scope: &str, author: u32, source: Source, at: SimTime) -> Option<Material> {
    if !eligible(w, author, at) || !w.creative.permits(scope) {
        return None;
    }
    let (title, pixels) = match source {
        Source::Tile { id } => {
            let art = w.creative.art.get(&id)?;
            if art.author != author {
                return None;
            }
            (art.title.clone(), Some(art.pixels.clone()))
        }
        Source::Work { id } => {
            let mut choices = w
                .residents
                .get(&author)?
                .works
                .iter()
                .filter(|x| x.id == id);
            let art = choices.next()?;
            if choices.next().is_some()
                || art.published.is_none_or(|p| p > at)
                || !label(&art.title)
            {
                return None;
            }
            (art.title.clone(), None)
        }
        s => (catalog::approved(w, scope, author, s, at)?, None),
    };
    Some(Material {
        source,
        author,
        title,
        pixels,
    })
}

impl Request {
    fn validate(&self, w: &World, at: SimTime) -> Result<(), Reason> {
        use Action::*;
        use Reason::*;
        let s = &w.creative;
        let a = self.actor;
        if self.expected_revision != w.journal_revision || self.expected_minute != at.0 {
            return Err(Stale);
        }
        if !s.permits(&self.world_id)
            || !active(w, a, at)
            || at.0 < s.last_minute
            || !key(&self.request_id)
        {
            return Err(Unavailable);
        }
        if s.requests.contains_key(&self.request_id) {
            return Err(Conflict);
        }
        // A full studio must still permit withdrawal, closing a pending
        // invitation and hiding a shot. Each reduces a bounded set.
        let closing = matches!(
            self.action,
            Withdraw { .. } | Answer { .. } | Cancel { .. } | Shot { source: None, .. }
        );
        if (!closing && s.requests.len() >= MAX_STEPS)
            || w.journal_revision >= 9_007_199_254_740_991
        {
            return Err(Full);
        }
        let own = |src: Source| -> Result<(), Reason> {
            resolve(w, &self.world_id, a, src, at).ok_or(Unavailable)?;
            if s.occupied(a, src) {
                return Err(Duplicate);
            }
            Ok(())
        };
        let available = |id: &i64| {
            s.boards
                .get(id)
                .filter(|b| s.available(w, &self.world_id, b, at))
                .ok_or(Unavailable)
        };
        match &self.action {
            Draw { title, pixels } => {
                if !label(title)
                    || pixels.len() != 36
                    || !pixels.bytes().all(|b| (b'0'..=b'5').contains(&b))
                    || pixels.as_bytes().windows(2).all(|p| p[0] == p[1])
                {
                    return Err(Invalid);
                }
                let mut count = 0;
                for art in s.art.values().filter(|x| x.author == a) {
                    if art.pixels == *pixels {
                        return Err(Duplicate);
                    }
                    count += 1;
                }
                if count >= MAX_ART {
                    return Err(Full);
                }
            }
            Make {
                title,
                source,
                partner,
                ..
            } => {
                if !label(title) || partner.is_some_and(|id| id == a || !active(w, id, at)) {
                    return Err(Invalid);
                }
                if s.boards.values().filter(|b| !b.retired).count() >= MAX_BOARDS {
                    return Err(Full);
                }
                own(*source)?;
            }
            Join { board, source, .. } => {
                let b = available(board)?;
                if !b.draft() || b.partner != Some(a) || b.ready() {
                    return Err(Unavailable);
                }
                own(*source)?;
            }
            Add { board, source } => {
                let b = available(board)?;
                if !b.draft() || !b.members.contains_key(&a) {
                    return Err(Unavailable);
                }
                // Leave room for the invited contributor.
                if b.blocks.len() + usize::from(!b.ready()) >= MAX_BLOCKS {
                    return Err(Full);
                }
                own(*source)?;
            }
            Arrange { board, layout } => {
                let b = available(board)?;
                if !b.draft() || !b.members.contains_key(&a) || b.layout == *layout {
                    return Err(Unavailable);
                }
            }
            Publish { board } => {
                let b = available(board)?;
                if !b.draft() || !b.ready() || b.owner != a {
                    return Err(Unavailable);
                }
                // Private sketches of other residents must not be probed by
                // saving the same pixels. Deduplicate *visible* work only.
                let mut public_pixels = std::collections::BTreeSet::new();
                for c in s
                    .boards
                    .values()
                    .filter(|x| x.release.is_some() && s.available(w, &self.world_id, x, at))
                {
                    for block in &c.blocks {
                        if let Source::Tile { id } = block.source {
                            public_pixels.insert(&s.art[&id].pixels);
                        }
                    }
                }
                for block in &b.blocks {
                    if let Source::Tile { id } = block.source {
                        if !public_pixels.insert(&s.art[&id].pixels) {
                            return Err(Duplicate);
                        }
                    }
                }
            }
            Withdraw { board } => {
                // Also allow either participant to close a broken board, and
                // the invitee to decline a private collaboration.
                if !s
                    .boards
                    .get(board)
                    .is_some_and(|b| !b.retired && b.party(a))
                {
                    return Err(Unavailable);
                }
            }
            Shot { board, source } => {
                let b = available(board)?;
                let m = b.members.get(&a).ok_or(Unavailable)?;
                if b.release.is_none()
                    || m.shot == *source
                    || source
                        .is_some_and(|x| !b.blocks.iter().any(|v| v.source == x && v.author == a))
                {
                    return Err(Unavailable);
                }
            }
            Invite { board, recipient } => {
                let b = available(board)?;
                if b.release.is_none()
                    || b.party(a)
                    || !active(w, *recipient, at)
                    || !b.members.get(recipient).is_some_and(|x| x.contact)
                {
                    return Err(Unavailable);
                }
                if s.invitations
                    .values()
                    .any(|l| l.from == a && l.to == *recipient && l.board == *board)
                {
                    return Err(Duplicate);
                }
            }
            Answer { invitation, .. } | Cancel { invitation } => {
                let l = s.invitations.get(invitation).ok_or(Unavailable)?;
                let is_answer = matches!(self.action, Answer { .. });
                if l.status != Reply::Waiting || (if is_answer { l.to } else { l.from }) != a {
                    return Err(Unavailable);
                }
                available(&l.board)?;
                if !eligible(w, l.from, at) || !eligible(w, l.to, at) {
                    return Err(Unavailable);
                }
            }
        }
        Ok(())
    }
}

impl Record {
    pub(crate) fn check(&self, w: &World, seq: i64, at: SimTime) -> anyhow::Result<()> {
        anyhow::ensure!(
            self.payload_version == 1
                && seq == w.journal_revision + 1
                && self.request.validate(w, at).is_ok(),
            "creative: invalid record at {seq}"
        );
        Ok(())
    }
    // Called only after the same validation on live writes and both replay paths.
    pub(crate) fn apply(&self, w: &mut World) {
        use Action::*;
        let q = &self.request;
        let a = q.actor;
        let seq = w.journal_revision + 1;
        let s = &mut w.creative;
        s.scope.get_or_insert_with(|| q.world_id.clone());
        s.last_minute = q.expected_minute;
        s.requests.insert(q.request_id.clone(), seq);
        let credit = |role, contact| Credit {
            role,
            contact,
            shot: None,
        };
        let block = |source| Block { author: a, source };
        match &q.action {
            Draw { title, pixels } => {
                s.art.insert(
                    seq,
                    Art {
                        author: a,
                        title: title.clone(),
                        pixels: pixels.clone(),
                    },
                );
            }
            Make {
                title,
                role,
                contact,
                source,
                partner,
                layout,
            } => {
                s.boards.insert(
                    seq,
                    Board {
                        title: title.clone(),
                        owner: a,
                        partner: *partner,
                        members: BTreeMap::from([(a, credit(*role, *contact))]),
                        blocks: vec![block(*source)],
                        layout: *layout,
                        release: None,
                        retired: false,
                    },
                );
            }
            Join {
                board,
                source,
                role,
                contact,
            } => {
                let b = s.boards.get_mut(board).expect("validated board");
                b.members.insert(a, credit(*role, *contact));
                b.blocks.push(block(*source));
            }
            Add { board, source } => s.boards.get_mut(board).unwrap().blocks.push(block(*source)),
            Arrange { board, layout } => s.boards.get_mut(board).unwrap().layout = *layout,
            Publish { board } => s.boards.get_mut(board).unwrap().release = Some(seq),
            Withdraw { board } => s.boards.get_mut(board).unwrap().retired = true,
            Shot { board, source } => {
                s.boards
                    .get_mut(board)
                    .unwrap()
                    .members
                    .get_mut(&a)
                    .unwrap()
                    .shot = *source
            }
            Invite { board, recipient } => {
                s.invitations.insert(
                    seq,
                    Letter {
                        board: *board,
                        from: a,
                        to: *recipient,
                        status: Reply::Waiting,
                    },
                );
            }
            Answer { invitation, accept } => {
                s.invitations.get_mut(invitation).unwrap().status = if *accept {
                    Reply::Interested
                } else {
                    Reply::Declined
                }
            }
            Cancel { invitation } => {
                s.invitations.get_mut(invitation).unwrap().status = Reply::Cancelled
            }
        }
    }
}
