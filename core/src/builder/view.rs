use super::*;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct PageRef {
    pub world_id: String,
    pub site_id: u64,
    pub page_id: u64,
    /// None means explicitly request the current edition, never a fallback.
    pub version: Option<u64>,
}
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Card {
    #[serde(flatten)]
    pub key: PageRef,
    pub owner_id: u32,
    pub route: String,
    pub state: &'static str,
    pub visibility: &'static str,
    pub title: String,
}
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct Published {
    #[serde(flatten)]
    pub page: Card,
    pub source_seq: i64,
    pub published_seq: i64,
    pub author: u32,
    pub at_minute: i64,
    pub content: Content,
}
#[derive(Debug, Serialize)]
pub struct Workspace {
    #[serde(flatten)]
    pub page: Card,
    pub owner: bool,
    pub editors: Option<Vec<u32>>,
    pub has_draft: bool,
    pub author: u32,
    pub content: Content,
    pub latest_visible: Option<u64>,
    pub versions: Vec<u64>,
}
pub struct Directory<'a> {
    pub(super) w: &'a World,
    pub(super) world_id: &'a str,
    pub(super) actor: Option<u32>,
}
impl Directory<'_> {
    pub fn revision(&self) -> i64 {
        self.w.journal_revision
    }
    pub fn minute(&self) -> i64 {
        self.w.now.0
    }
    fn card(&self, id: u64, p: &Page, version: Option<u64>, draft: &Draft) -> Card {
        Card {
            key: PageRef {
                world_id: self.world_id.into(),
                site_id: p.site_id,
                page_id: id,
                version,
            },
            owner_id: p.owner_id,
            route: p.route.clone(),
            state: if version.is_none() {
                "draft"
            } else {
                "published"
            },
            visibility: if version.is_none() {
                "private"
            } else {
                "public"
            },
            title: draft.content.title.clone(),
        }
    }
    fn current(&self, id: u64, p: &Page, editing: bool) -> Option<Card> {
        if !p.available(self.w, self.world_id, self.w.now) {
            return None;
        }
        if editing {
            if !p.member(self.actor?) {
                return None;
            }
            if let Some(d) = &p.draft {
                return Some(self.card(id, p, None, d));
            }
        }
        let v = p.version();
        if v < p.first_visible {
            // A withdrawn document may only be reopened privately by its owner.
            if !editing || self.actor != Some(p.owner_id) {
                return None;
            }
            return Some(self.card(id, p, None, &p.edition(v)?.draft));
        }
        Some(self.card(id, p, Some(v), &p.edition(v)?.draft))
    }
    /// Bounded cards only, no preview bodies or editor list.
    pub fn list(&self, after: u64, editing: bool) -> Vec<Card> {
        use std::ops::Bound::{Excluded, Unbounded};
        self.w
            .builder
            .pages
            .range((Excluded(after), Unbounded))
            .filter_map(|(id, p)| self.current(*id, p, editing))
            .take(32)
            .collect()
    }
    /// Chronological diary: one latest public card for each entry. Use
    /// publication order, not creation order or the time of a private edit.
    pub fn diary(&self, owner: u32) -> Vec<Card> {
        let mut entries: Vec<_> = self
            .w
            .builder
            .pages
            .iter()
            .filter(|(_, page)| page.owner_id == owner && page.route == "/diary")
            .filter_map(|(id, page)| {
                let card = self.current(*id, page, false)?;
                Some((page.editions.last()?.published_seq, card))
            })
            .collect();
        // At most MAX_PAGES per author; no bodies or editor lists.
        entries.sort_by_key(|(seq, _)| std::cmp::Reverse(*seq));
        entries.into_iter().map(|(_, card)| card).collect()
    }

    pub fn workspace(&self, id: u64) -> Option<Workspace> {
        let p = self.w.builder.pages.get(&id)?;
        let page = self.current(id, p, true)?;
        let owner = self.actor == Some(p.owner_id);
        let d = p
            .draft
            .as_ref()
            .or_else(|| p.editions.last().map(|e| &e.draft))?;
        let v = p.version();
        Some(Workspace {
            page,
            owner,
            editors: owner.then(|| p.editors.iter().copied().collect()),
            has_draft: p.draft.is_some(),
            author: d.author,
            content: d.content.clone(),
            latest_visible: (v >= p.first_visible).then_some(v),
            versions: if owner {
                (1..=v).rev().collect()
            } else {
                vec![]
            },
        })
    }
    pub fn open(&self, key: &PageRef) -> Option<Published> {
        let p = self.w.builder.pages.get(&key.page_id)?;
        let v = key.version.unwrap_or_else(|| p.version());
        if key.world_id != self.world_id
            || key.site_id != p.site_id
            || !p.available(self.w, self.world_id, self.w.now)
            || v < p.first_visible
        {
            return None;
        }
        let e = p.edition(v)?;
        Some(Published {
            page: self.card(key.page_id, p, Some(v), &e.draft),
            source_seq: e.draft.source_seq,
            published_seq: e.published_seq,
            author: e.draft.author,
            at_minute: e.at_minute,
            content: e.draft.content.clone(),
        })
    }
}
