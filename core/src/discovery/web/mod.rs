//! Optional, stateless discovery over trusted, current public editions.
//! The host, not an API client, supplies the save identity, viewer and source.
//! Keep only Target between frames; fetch a fresh view before every display,
//! click, update or acknowledgment. Nothing here spends a resident's time.
mod graph;
pub(crate) mod r6;
use graph::{Graph, Node};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const MAX: u64 = (1 << 53) - 1;
const MAX_ROWS: usize = 10_000;
const MAX_WATCHES: usize = 128;

fn id(n: u64) -> bool {
    (1..=MAX).contains(&n)
}
fn number(s: &str) -> Option<u64> {
    let n = s.parse::<u64>().ok()?;
    (id(n) && n.to_string() == s).then_some(n)
}
fn world(s: &str) -> bool {
    (1..=128).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-:".contains(&b))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Order {
    Popular,
    /// Stable schedule offset chosen by the host, e.g. reader hash + week.
    Rotate(u64),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Viewer {
    Observer,
    Resident(u32),
    Account { resident: u32, account: u64 },
}

impl Viewer {
    fn valid(self) -> bool {
        match self {
            Self::Observer => true,
            Self::Resident(r) => r > 0,
            Self::Account { resident, account } => resident > 0 && id(account),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Page,
    Post,
}

#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub world_id: String,
    pub kind: Kind,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app_id: Option<u64>,
    pub id: u64,
    pub version: u64,
}

impl Target {
    fn valid(&self, save: &str) -> bool {
        self.world_id == save
            && id(self.id)
            && id(self.version)
            && self.app_id.is_none_or(id)
            && (self.kind != Kind::Post || self.app_id.is_some())
    }
    /// Resolve these *candidates* against previously published editions only.
    pub fn post_links(save: &str, app_id: u64, text: &str) -> BTreeSet<Self> {
        if !world(save) || !id(app_id) {
            return BTreeSet::new();
        }
        text.split_whitespace()
            .filter_map(r6::citation)
            .take(32)
            .map(|p| Self {
                world_id: save.into(),
                kind: Kind::Post,
                app_id: Some(app_id),
                id: p.into(),
                version: 1,
            })
            .collect()
    }

    /// Strict, local, inert standalone symbols, never a substring of an URL.
    /// For a standalone page [[page:12:3]] in this save. No DNS, script,
    /// link following or read permission follows from parsing.
    pub fn page_links(save: &str, text: &str) -> BTreeSet<Self> {
        if !world(save) {
            return BTreeSet::new();
        }
        text.split_whitespace()
            .filter_map(|s| {
                let (page, v) = s
                    .strip_prefix("[[page:")?
                    .strip_suffix("]]")?
                    .split_once(':')?;
                Some(Self {
                    world_id: save.into(),
                    kind: Kind::Page,
                    app_id: None,
                    id: number(page)?,
                    version: number(v)?,
                })
            })
            .take(32)
            .collect()
    }
}

/// The public host-side identity of a website or a public author channel.
/// Not a personal owner ID. Names and routes are never identity.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Site {
    kind: Kind,
    app_id: Option<u64>,
    site_id: u64,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Edition {
    pub target: Target,
    pub site_id: u64,
    pub source_seq: u64,
    pub published_minute: i64,
    pub topic: String,
    pub likes: u32,
    pub links: BTreeSet<Target>,
}
impl Edition {
    fn site(&self) -> Site {
        Site {
            kind: self.target.kind,
            app_id: self.target.app_id,
            site_id: self.site_id,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Head<'a> {
    pub world_id: &'a str,
    pub revision: u64,
    pub at_minute: i64,
}

/// Trusted current source, e.g. #108 page(None, ...) and resolve. Must
/// enforce observer AND viewer Find/Open, listed, live, public context,
/// unexpired, exact release, and only public link metadata. The methods
/// must share the same head; change it on any access or data change.
/// None means no usable snapshot; omit denied objects completely.
pub trait Source {
    fn head(&self) -> Option<Head<'_>>;
    fn visible(&self, viewer: Viewer) -> Option<Vec<Edition>>;
    fn resolve(&self, viewer: Viewer, target: &Target) -> Option<Edition>;
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Card {
    pub target: Target,
    pub source_seq: u64,
    pub published_minute: i64,
    pub topic: String,
    pub incoming_groups: usize,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Watch {
    site: Site,
    since: u64,
    // One ActionResolved can contain multiple publications by one author.
    through_id: u64,
}

/// Private viewer preferences, stored by the host alongside profile settings.
/// No page bodies, world events, resident decisions, billing or user directory.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Preferences {
    version: u8,
    world_id: String,
    viewer: Viewer,
    watches: Vec<Watch>,
}

/// The host constructs one enabled instance for this viewer, or uses
/// Default for OFF. Never choose a world or viewer from profile bytes.
#[derive(Default)]
pub struct Discovery(Option<Preferences>);

struct Snapshot {
    rows: BTreeMap<Target, Edition>,
    docs: BTreeMap<Target, Node<Site, Target>>,
    graph: Graph<Target>,
    revision: u64,
}
impl Snapshot {
    fn card(&self, key: &Target) -> Option<Card> {
        let row = self.rows.get(key)?;
        Some(Card {
            target: key.clone(),
            source_seq: row.source_seq,
            published_minute: row.published_minute,
            topic: row.topic.clone(),
            incoming_groups: self.graph.votes.get(key).copied().unwrap_or_default(),
        })
    }
    fn notices(&self, watches: &[Watch]) -> Vec<Card> {
        let by_site: BTreeMap<_, _> = watches
            .iter()
            .map(|w| (w.site, (w.since, w.through_id)))
            .collect();
        let mut result: Vec<_> = self
            .rows
            .values()
            .filter(|e| {
                by_site
                    .get(&e.site())
                    .is_some_and(|since| (e.source_seq, e.target.id) > *since)
            })
            .filter_map(|e| self.card(&e.target))
            .collect();
        result.sort_by_key(|c| (c.source_seq, c.target.id));
        result.truncate(32);
        result
    }
}

impl Discovery {
    pub fn enable(save: &str, viewer: Viewer) -> Option<Self> {
        (world(save) && viewer.valid()).then(|| {
            Self(Some(Preferences {
                world_id: save.into(),
                viewer,
                version: 1,
                watches: vec![],
            }))
        })
    }

    pub fn restore(save: &str, viewer: Viewer, bytes: &[u8]) -> Option<Self> {
        if bytes.len() > 32 * 1024 {
            return None;
        }
        let p: Preferences = serde_json::from_slice(bytes).ok()?;
        let mut seen = BTreeSet::new();
        (world(save)
            && viewer.valid()
            && p.version == 1
            && p.world_id == save
            && p.viewer == viewer
            && p.watches.len() <= MAX_WATCHES
            && p.watches.iter().all(|w| {
                id(w.since)
                    && id(w.through_id)
                    && id(w.site.site_id)
                    && w.site.app_id.is_none_or(id)
                    && (w.site.kind != Kind::Post || w.site.app_id.is_some())
                    && seen.insert(w.site)
            }))
        .then_some(Self(Some(p)))
    }

    pub fn save(&self) -> Option<Vec<u8>> {
        serde_json::to_vec(self.0.as_ref()?).ok()
    }

    fn snapshot(&self, src: &dyn Source) -> Option<Snapshot> {
        let p = self.0.as_ref()?;
        let h = src.head()?;
        if h.world_id != p.world_id
            || !id(h.revision)
            || !(0..=MAX as i64).contains(&h.at_minute)
            || p.watches.iter().any(|w| w.since > h.revision)
        {
            return None;
        }
        let all = src.visible(p.viewer)?;
        if all.len() > MAX_ROWS {
            return None;
        }
        let mut rows = BTreeMap::new();
        let mut docs = BTreeMap::new();
        let mut seen = BTreeSet::new();
        for mut row in all {
            let t = &row.target;
            if !t.valid(h.world_id)
                || !id(row.site_id)
                || !seen.insert((t.kind, t.app_id, t.id))
                || !(1..=h.revision).contains(&row.source_seq)
                || !(0..=h.at_minute).contains(&row.published_minute)
                || row.topic.len() > 256
                || row.topic.chars().any(char::is_control)
                || row.links.len() > 32
                || src.resolve(p.viewer, t)? != row
                || (p.viewer != Viewer::Observer && src.resolve(Viewer::Observer, t)? != row)
            {
                return None;
            }
            row.links.retain(|to| to.valid(h.world_id));
            docs.insert(
                t.clone(),
                Node {
                    site: row.site(),
                    likes: row.likes,
                    links: std::mem::take(&mut row.links),
                },
            );
            rows.insert(t.clone(), row);
        }
        if src.head() != Some(h) {
            return None;
        }
        let graph = Graph::build(&docs);
        Some(Snapshot {
            rows,
            docs,
            graph,
            revision: h.revision,
        })
    }

    /// No keywords or initial site required; topic is an optional exact
    /// section, not a full text query. Limit also applies to filtered shelves.
    pub fn browse(
        &self,
        src: &dyn Source,
        topic: Option<&str>,
        order: Order,
        limit: usize,
    ) -> Option<Vec<Card>> {
        if !(1..=32).contains(&limit) {
            return None;
        }
        let s = self.snapshot(src)?;
        let keys = s.graph.rank(
            &s.docs,
            |key| topic.is_none_or(|q| q == s.rows[key].topic),
            order,
            limit,
        );
        keys.iter().map(|k| s.card(k)).collect()
    }

    pub fn incoming(&self, src: &dyn Source, key: &Target) -> Option<Vec<Card>> {
        let s = self.snapshot(src)?;
        s.rows.get(key)?;
        s.graph
            .incoming
            .get(key)
            .into_iter()
            .flatten()
            .take(32)
            .map(|from| s.card(from))
            .collect()
    }

    pub fn outgoing(&self, src: &dyn Source, key: &Target) -> Option<Vec<Card>> {
        let s = self.snapshot(src)?;
        Some(
            s.docs
                .get(key)?
                .links
                .iter()
                .filter(|to| *to != key)
                .filter_map(|to| s.card(to))
                .take(32)
                .collect(),
        )
    }

    /// Resolve both ends of an actual transition. A card is not a permission.
    /// The host still opens the exact target through the current renderer.
    pub fn open(&self, src: &dyn Source, from: Option<&Target>, key: &Target) -> Option<Card> {
        let s = self.snapshot(src)?;
        if let Some(previous) = from {
            if previous == key || !s.docs.get(previous)?.links.contains(key) {
                return None;
            }
        }
        s.card(key)
    }

    /// This subscription belongs to the observer/profile, not to the actor.
    /// Retries preserve the cursor instead of swallowing unread editions.
    pub fn subscribe(&mut self, src: &dyn Source, key: &Target) -> Option<bool> {
        let s = self.snapshot(src)?;
        let site = s.rows.get(key)?.site();
        let watches = &mut self.0.as_mut()?.watches;
        if watches.iter().any(|w| w.site == site) {
            return Some(false);
        }
        if watches.len() >= MAX_WATCHES {
            return None;
        }
        watches.push(Watch {
            site,
            since: s.revision,
            through_id: MAX,
        });
        Some(true)
    }

    pub fn unsubscribe(&mut self, src: &dyn Source, key: &Target) -> Option<bool> {
        let site = self.snapshot(src)?.rows.get(key)?.site();
        let watches = &mut self.0.as_mut()?.watches;
        let before = watches.len();
        watches.retain(|w| w.site != site);
        Some(watches.len() != before)
    }

    pub fn updates(&self, src: &dyn Source) -> Option<Vec<Card>> {
        Some(self.snapshot(src)?.notices(&self.0.as_ref()?.watches))
    }

    /// Never let a stale/fabricated/high-sequence click silently acknowledge
    /// another unread result. Acknowledgment is explicit, not a side effect.
    pub fn acknowledge(&mut self, src: &dyn Source, card: &Card) -> Option<bool> {
        let s = self.snapshot(src)?;
        let site = s.rows.get(&card.target)?.site();
        let watches = &mut self.0.as_mut()?.watches;
        let Some(first) = s.notices(watches).into_iter().next() else {
            return Some(false);
        };
        if first != *card {
            return Some(false);
        }
        let watch = watches.iter_mut().find(|w| w.site == site)?;
        watch.since = card.source_seq;
        watch.through_id = card.target.id;
        Some(true)
    }

    /// Works after withdrawal: no need to reopen a private page to unsubscribe.
    pub fn cancel(&mut self) -> bool {
        let Some(p) = self.0.as_mut() else {
            return false;
        };
        let changed = !p.watches.is_empty();
        p.watches.clear();
        changed
    }
}
