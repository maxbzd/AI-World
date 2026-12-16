use super::*;
use crate::sim::Sim;
use anyhow::{Result, ensure};

/// Cursor is a seq, never a user name, page position or a seed.
#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Filter {
    pub page_id: Option<u64>,
    pub version: Option<u64>,
    pub after_page: Option<u64>,
    pub before_entry: Option<i64>,
    /// Exact publication event of the host page. Only a bound form can match.
    pub source_seq: Option<i64>,
}

#[derive(Debug, Serialize)]
pub struct Card {
    #[serde(flatten)]
    pub page: Page,
    pub taken: bool,
    /// Aggregate only. No ballots belonging to other people are returned.
    pub votes: Option<[usize; 2]>,
}
#[derive(Debug, Serialize)]
pub struct View {
    pub world_id: String,
    pub revision: i64,
    pub minute: i64,
    pub actor: Option<u32>,
    pub pages: Vec<Card>,
    pub more_pages: bool,
    pub entries: Vec<Submission>,
    pub more_entries: bool,
}
impl Sim {
    pub fn forms_view(&self, access: Access<'_>, q: Filter) -> Result<View> {
        let Some((world_id, actor, linked)) = access.scope() else {
            anyhow::bail!("forms disabled")
        };
        let w = &self.world;
        ensure!(
            key(world_id) && actor.is_none_or(|a| available(w, a, w.now)),
            "unavailable"
        );
        ensure!(
            q.version.is_none() || q.page_id.is_some(),
            "missing page id"
        );
        if let Some(seq) = q.source_seq {
            ensure!(
                linked
                    && (1..=MAX).contains(&seq)
                    && q.page_id.is_some()
                    && q.version.is_some()
                    && q.after_page.is_none(),
                "invalid host edition pin"
            );
        }
        let conn = self.store.forms_connection()?;
        ensure!(
            journal::snapshot(conn)? == (w.journal_revision, w.now.0),
            "stale save"
        );
        let empty = Scope::default();
        let s = w.forms.0.get(world_id).unwrap_or(&empty);
        ensure!(s.last_minute <= w.now.0, "invalid clock");
        let mut pages = s
            .pages
            .values()
            .filter(|p| {
                !p.closed
                    && p.target.page_id > q.after_page.unwrap_or(0)
                    && q.page_id.is_none_or(|id| p.target.page_id == id)
                    && q.version.is_none_or(|v| p.target.version == v)
                    && (linked || p.terms.source.is_none())
                    && q.source_seq.is_none_or(|seq| {
                        p.terms
                            .source
                            .as_ref()
                            .is_some_and(|host| host.published_seq == seq)
                    })
                    && available(w, p.target.owner_id, w.now)
                    && source_available(w, world_id, p.target.owner_id, &p.terms, w.now)
            })
            .take(33)
            .map(|p| {
                let mut votes =
                    matches!(p.terms.service, Service::Vote { .. }).then_some([0usize; 2]);
                let mut taken = false;
                if votes.is_some() || p.terms.slot().is_some() {
                    for e in s.entries.values().filter(|e| {
                        e.cancelled_seq.is_none() && e.target.page_id == p.target.page_id
                    }) {
                        if let (Some((a, b)), Some((c, d))) = (p.terms.slot(), e.terms.slot()) {
                            taken |= a < d && c < b;
                        }
                        if s.same_answers(p, &e.target)
                            && let (Some(counts), Answer::Vote { option }) = (&mut votes, &e.answer)
                        {
                            counts[*option as usize] += 1;
                        }
                    }
                }
                Card {
                    page: p.clone(),
                    taken,
                    votes,
                }
            })
            .collect::<Vec<_>>();
        let more_pages = pages.len() > 32;
        pages.truncate(32);
        let mut entries = vec![];
        if let Some(id) = actor {
            entries = s
                .entries
                .range(..q.before_entry.unwrap_or(i64::MAX))
                .rev()
                .map(|(_, e)| e)
                .filter(|e| linked || e.terms.source.is_none())
                .filter(|e| {
                    q.source_seq.is_none()
                        || pages
                            .first()
                            .is_some_and(|card| s.same_answers(&card.page, &e.target))
                })
                .filter(|e| {
                    e.actor == id
                        || (e.target.owner_id == id
                            && e.cancelled_seq.is_none()
                            && !matches!(e.answer, Answer::Vote { .. }))
                })
                .take(33)
                .cloned()
                .collect();
        }
        let more_entries = entries.len() > 32;
        entries.truncate(32);
        ensure!(
            journal::snapshot(conn)? == (w.journal_revision, w.now.0),
            "world changed during read"
        );
        Ok(View {
            world_id: world_id.into(),
            revision: w.journal_revision,
            minute: w.now.0,
            actor,
            pages,
            more_pages,
            entries,
            more_entries,
        })
    }
}
