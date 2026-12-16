use super::*;
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct PublicAction {
    pub event_id: Id,
    pub at_minute: i64,
    pub app_id: Id,
    pub actor_account_id: Id,
    pub kind: Kind,
    pub target_kind: Target,
    pub target_id: Id,
    pub parent_id: Option<Id>,
    pub origin_post_id: Option<PostId>,
    pub text: Option<String>,
    pub visibility: Visibility,
    pub actor: Profile,
    pub depth: u8,
    pub parent_missing: bool,
    pub new_post_id: Option<PostId>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub recipient_account_id: Option<Id>,
}
#[derive(Debug, Default, Clone, PartialEq, Eq, Serialize)]
pub struct Counts {
    pub likes: usize,
    pub comments: usize,
    pub reposts: usize,
    pub quotes: usize,
    pub copies: usize,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Thread {
    pub account: Profile,
    pub post: Material,
    pub publication_kind: Option<Kind>,
    pub counts: Counts,
    pub comments: Vec<PublicAction>,
    pub next: Option<Id>,
    pub as_of_minute: i64,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Page {
    pub items: Vec<PublicAction>,
    pub next: Option<Id>,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tab {
    Comments,
    Likes,
    Reposts,
    Quotes,
    Copies,
}
impl Tab {
    fn matches(self, k: Kind) -> bool {
        matches!(
            (self, k),
            (Self::Comments, Kind::Comment | Kind::Reply)
                | (Self::Likes, Kind::Like)
                | (Self::Quotes, Kind::Quote)
                | (Self::Reposts, Kind::Repost)
                | (Self::Copies, Kind::Copy)
        )
    }
}
impl Index {
    /// Reauthorize the full derivation chain. A quote has its own PostId and
    /// discussion; a repost is a link only. A hidden ancestor closes the chain.
    pub fn material(
        &self,
        g: &impl Gate,
        who: Option<Id>,
        id: PostId,
        now: i64,
    ) -> Option<(Material, usize)> {
        let mut cur = id;
        let mut result = None;
        // A former intermediary may no longer have access even if the
        // observer does. Check every contributor against its whole ancestry.
        let mut via = Vec::new();
        for depth in 0..=MAX_ORIGINS {
            if let Some(eid) = self.publications.get(&cur) {
                let v = self.live.get(eid)?;
                let account = g.profile(who, v.actor)?;
                for &id in &via {
                    g.profile(Some(id), v.actor)?;
                }
                g.profile(Some(v.source), v.source)?;
                via.push(v.source);
                if v.at_minute > now
                    || v.post >= cur
                    || v.child != Some(cur)
                    || account.app_id != v.app
                {
                    return None;
                }
                if result.is_none() {
                    result = Some(Material {
                        post_id: cur,
                        app_id: v.app,
                        account_id: v.actor,
                        format: "short_text".into(),
                        created_minute: v.at_minute,
                        visibility: v.visibility,
                        text: v.text.clone()?,
                        origin_post_id: Some(v.post),
                        expires_minute: None,
                        estimated_likes: None,
                        estimated_comments: None,
                    });
                }
                cur = v.post;
            } else {
                let p = g.original(who, cur)?;
                for id in via {
                    g.original(Some(id), cur)?;
                }
                if p.post_id != cur
                    || p.created_minute > now
                    || p.expires_minute.is_some_and(|end| now >= end)
                    || p.origin_post_id.is_some()
                    || g.profile(who, p.account_id)?.app_id != p.app_id
                {
                    return None;
                }
                if depth > 0
                    && (p.visibility != Visibility::Public || g.original(None, cur).is_none())
                {
                    return None;
                }
                return Some((result.unwrap_or(p), depth));
            }
        }
        None
    }
    fn render(&self, g: &impl Gate, who: Option<Id>, v: &Entry, now: i64) -> Option<PublicAction> {
        if v.at_minute > now {
            return None;
        }
        let actor = g.profile(who, v.actor)?;
        if actor.app_id != v.app {
            return None;
        }
        if let Some(child) = v.child {
            self.material(g, who, child, now)?;
        }
        let parent = v.parent.filter(|id| {
            self.live
                .get(id)
                .is_some_and(|a| a.at_minute <= now && g.profile(who, a.actor).is_some())
        });
        Some(PublicAction {
            event_id: v.event_id,
            at_minute: v.at_minute,
            app_id: v.app,
            actor_account_id: v.actor,
            kind: v.kind,
            target_kind: if parent.is_some() {
                Target::Comment
            } else {
                Target::Post
            },
            target_id: parent.unwrap_or(v.post.into()),
            parent_id: parent,
            origin_post_id: matches!(
                v.kind,
                Kind::Quote | Kind::Copy | Kind::Repost | Kind::Share
            )
            .then_some(v.post),
            text: v.text.clone(),
            visibility: v.visibility,
            actor,
            depth: v.depth,
            parent_missing: v.parent.is_some() && parent.is_none(),
            new_post_id: v.child,
            recipient_account_id: v.recipient,
        })
    }
    /// A keyset cursor is not a permission. The exact counts are computed
    /// over the complete *visible* discussion, never just the loaded page.
    pub fn page(
        &self,
        g: &impl Gate,
        who: Option<Id>,
        post: PostId,
        now: i64,
        tab: Tab,
        after: Id,
        limit: usize,
    ) -> Option<(Counts, Page)> {
        self.material(g, who, post, now)?;
        let mut counts = Counts::default();
        let mut items = Vec::new();
        let mut next = None;
        for seq in self.by_post.get(&post).into_iter().flatten() {
            let v = self.live.get(seq)?;
            if v.at_minute > now || g.profile(who, v.actor).is_none() {
                continue;
            }
            if v.kind == Kind::Repost && self.material(g, Some(v.actor), v.post, now).is_none() {
                continue;
            }
            if let Some(id) = v.child
                && self.material(g, who, id, now).is_none()
            {
                continue;
            }
            match v.kind {
                Kind::Like => counts.likes += 1,
                Kind::Comment | Kind::Reply => counts.comments += 1,
                Kind::Repost => counts.reposts += 1,
                Kind::Quote => counts.quotes += 1,
                Kind::Copy => counts.copies += 1,
                _ => continue,
            }
            if *seq > after && tab.matches(v.kind) {
                if items.len() < limit.clamp(1, PAGE) {
                    items.push(self.render(g, who, v, now)?);
                } else if next.is_none() {
                    next = items.last().map(|a| a.event_id);
                }
            }
        }
        Some((counts, Page { items, next }))
    }
    pub fn thread(
        &self,
        g: &impl Gate,
        who: Option<Id>,
        id: PostId,
        now: i64,
        after: Id,
        limit: usize,
    ) -> Option<Thread> {
        let (post, _) = self.material(g, who, id, now)?;
        let account = g.profile(who, post.account_id)?;
        let (counts, page) = self.page(g, who, id, now, Tab::Comments, after, limit)?;
        Some(Thread {
            account,
            publication_kind: self
                .publications
                .get(&id)
                .and_then(|n| self.live.get(n))
                .map(|v| v.kind),
            post,
            counts,
            comments: page.items,
            next: page.next,
            as_of_minute: now,
        })
    }
    /// No private totals, no inaccessible post IDs, no snapshots of hidden text.
    pub fn private(
        &self,
        g: &impl Gate,
        resident: u32,
        actor: Id,
        now: i64,
        after: Id,
        limit: usize,
    ) -> Option<Page> {
        if !g.controls(resident, actor) || !g.personal(actor) {
            return None;
        }
        let who = Some(actor);
        g.profile(who, actor)?;
        let mut items = Vec::new();
        let mut next = None;
        for id in self
            .personal
            .get(&actor)
            .into_iter()
            .flatten()
            .filter(|id| **id > after)
        {
            let v = self.live.get(id)?;
            if self.material(g, who, v.post, now).is_none()
                || self.material(g, Some(v.actor), v.post, now).is_none()
                || v.recipient.is_some_and(|to| g.profile(who, to).is_none())
            {
                continue;
            }
            if let Some(a) = self.render(g, who, v, now) {
                if items.len() >= limit.clamp(1, PAGE) {
                    next = items.last().map(|x: &PublicAction| x.event_id);
                    break;
                }
                items.push(a);
            }
        }
        Some(Page { items, next })
    }
}
