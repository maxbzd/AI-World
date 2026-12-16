//! Compile only after applying #108 and #102 to a disposable checkout.
//! Index::page(None) and Index::resolve use the current viewer; no query text.
use aiworld_core::{builder as b, discovery::web as d, index as i, sim::Sim};
use i::Source as _;
use std::collections::BTreeMap;

pub fn viewer(v: d::Viewer) -> i::Viewer {
    match v {
        d::Viewer::Observer => i::Viewer::Observer,
        d::Viewer::Resident(id) => i::Viewer::Resident(id),
        d::Viewer::Account { resident, account } => i::Viewer::Account { resident, account },
    }
}

pub struct Bridge<'a> {
    pub index: &'a i::Index,
    pub source: &'a dyn i::Source,
    /// From this same immutable save. Used only to identify a public R6 author
    /// channel, never to look up the identity behind a website.
    pub sim: &'a Sim,
}
impl Bridge<'_> {
    fn map(&self, h: i::Hit<'_>) -> Option<d::Edition> {
        let t = h.target;
        let (kind, site_id, topic, likes, links) = match t.kind {
            i::Kind::Page if t.app_id.is_none() => {
                // Standalone 102 pages use site_id = page_id. Pages::read()
                // verified this; registered sites need a different adapter.
                let topic = h
                    .title
                    .split_whitespace()
                    .next()?
                    .strip_prefix('#')
                    .unwrap_or("general");
                (
                    d::Kind::Page,
                    t.id,
                    topic,
                    0,
                    d::Target::page_links(&t.world_id, h.text),
                )
            }
            i::Kind::Post if t.app_id == Some(i::r6::HISTORY) && t.version == 1 => {
                let post = self
                    .sim
                    .world
                    .posts
                    .iter()
                    .find(|p| u64::from(p.id) == t.id)?;
                if post.at.0 != h.published_minute || post.text != h.text || post.topic != h.title {
                    return None;
                }
                (
                    d::Kind::Post,
                    post.author.into(),
                    h.title,
                    post.likes,
                    d::Target::post_links(&t.world_id, i::r6::HISTORY, h.text)
                        .into_iter()
                        .filter(|link| {
                            link.id < t.id
                                && self
                                    .sim
                                    .world
                                    .posts
                                    .iter()
                                    .any(|p| u64::from(p.id) == link.id && p.at <= post.at)
                        })
                        .collect(),
                )
            }
            _ => return None,
        };
        Some(d::Edition {
            target: d::Target {
                kind,
                id: t.id,
                version: t.version,
                app_id: t.app_id,
                world_id: t.world_id,
            },
            site_id,
            topic: topic.into(),
            links,
            likes,
            source_seq: h.source_seq,
            published_minute: h.published_minute,
        })
    }
}

impl d::Source for Bridge<'_> {
    fn head(&self) -> Option<d::Head<'_>> {
        let h = self.source.head()?;
        Some(d::Head {
            world_id: h.world_id,
            revision: h.revision,
            at_minute: h.at_minute,
        })
    }
    fn visible(&self, v: d::Viewer) -> Option<Vec<d::Edition>> {
        let mut out = vec![];
        let mut after = None;
        loop {
            let hits = self
                .index
                .page(self.source, viewer(v), None, after, 128)
                .ok()?;
            if hits.is_empty() {
                return Some(out);
            }
            for hit in hits {
                after = Some(hit.target.key());
                out.push(self.map(hit)?);
                if out.len() > 10_000 {
                    return None;
                }
            }
        }
    }
    fn resolve(&self, v: d::Viewer, t: &d::Target) -> Option<d::Edition> {
        self.map(self.index.resolve(
            self.source,
            viewer(v),
            &i::Target {
                world_id: t.world_id.clone(),
                version: t.version,
                id: t.id,
                app_id: t.app_id,
                kind: match t.kind {
                    d::Kind::Page => i::Kind::Page,
                    d::Kind::Post => i::Kind::Post,
                },
            },
        )?)
    }
}

// #102 has public standalone sites and drafts. Import ONLY listed, current
// editions, no contact/owner data, preview, workspace or arbitrary block JSON.
pub struct Pages<'a> {
    sim: &'a Sim,
    save: &'a str,
    rows: BTreeMap<i::Key, (b::Published, String)>,
}
fn access(save: &str, actor: Option<u32>) -> b::Access<'_> {
    b::Access::Enabled {
        world_id: save,
        actor,
    }
}
impl<'a> Pages<'a> {
    pub fn read(sim: &'a Sim, save: &'a str) -> Option<Self> {
        if sim.world.residents.values().any(|r| r.real) {
            return None;
        }
        let rows = sim
            .read_builder(access(save, None), |dir| {
                let mut rows = BTreeMap::new();
                let mut last = 0;
                loop {
                    let cards = dir.list(last, false);
                    if cards.is_empty() {
                        return Some(rows);
                    }
                    for card in cards {
                        if card.key.page_id <= last
                            || card.key.site_id != card.key.page_id
                            || card.key.world_id != save
                            || card.visibility != "public"
                            || card.state != "published"
                        {
                            return None;
                        }
                        last = card.key.page_id;
                        let p = dir.open(&card.key)?;
                        if p.page != card || p.page.key.version.is_none() {
                            return None;
                        }
                        let text = p
                            .content
                            .blocks
                            .iter()
                            .filter_map(|block| match block {
                                b::Block::Text { text } => Some(text.as_str()),
                                _ => None,
                            })
                            .collect::<Vec<_>>()
                            .join("\n");
                        let key = i::Key {
                            kind: i::Kind::Page,
                            id: last,
                            app_id: None,
                        };
                        rows.insert(key, (p, text));
                        if rows.len() > 10_000 {
                            return None;
                        }
                    }
                }
            })
            .ok()??;
        Some(Self { sim, save, rows })
    }
}
impl i::Source for Pages<'_> {
    fn head(&self) -> Option<i::Head<'_>> {
        self.sim
            .read_builder(access(self.save, None), |dir| {
                Some(i::Head {
                    world_id: self.save,
                    revision: dir.revision().try_into().ok()?,
                    at_minute: dir.minute(),
                })
            })
            .ok()?
    }
    fn keys(&self) -> Vec<i::Key> {
        self.rows.keys().copied().collect()
    }
    fn find(&self, v: i::Viewer, key: i::Key) -> Option<i::Metadata> {
        let actor = match v {
            i::Viewer::Observer => None,
            i::Viewer::Resident(id) => Some(id),
            _ => return None,
        };
        let (p, _) = self.rows.get(&key)?;
        self.sim
            .read_builder(access(self.save, actor), |dir| {
                if &dir.open(&p.page.key)? != p {
                    return None;
                }
                Some(i::Metadata {
                    target: i::Target {
                        world_id: self.save.into(),
                        kind: key.kind,
                        id: key.id,
                        version: p.page.key.version?,
                        app_id: key.app_id,
                    },
                    source_seq: p.published_seq.try_into().ok()?,
                    published_minute: p.at_minute,
                    expires_minute: None,
                    language: None,
                    status: i::Status::Live,
                    visibility: i::Visibility::Public,
                    public_context: true,
                    listed: true,
                })
            })
            .ok()?
    }
    fn open(&self, v: i::Viewer, t: &i::Target) -> Option<i::Content<'_>> {
        let m = self.find(v, t.key())?;
        if m.target != *t {
            return None;
        }
        let (p, text) = self.rows.get(&t.key())?;
        Some(i::Content {
            target: m.target,
            title: &p.content.title,
            text,
        })
    }
}
