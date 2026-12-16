//! A compact, read-only index for the live site resolver. The address host
//! still checks the user's Link with its own resolver before calling this.
use super::*;
use crate::sim::Sim;
use anyhow::{Result, ensure};

#[derive(Debug, Serialize)]
pub struct EditionPin<'a> {
    pub world_id: &'a str,
    pub site_id: u64,
    pub page_id: u64,
    pub version: u64,
    pub published_seq: i64,
}
impl EditionPin<'_> {
    fn matches(&self, source: &Target) -> bool {
        self.world_id == source.world_id
            && self.site_id == source.site_id
            && self.page_id == source.page_id
            && self.version == source.version
            && self.published_seq == source.published_seq
    }
}

#[derive(Debug, Serialize)]
pub struct FormPointer {
    page_id: u64,
    version: u64,
    kind: &'static str,
}
impl From<&Page> for FormPointer {
    fn from(p: &Page) -> Self {
        Self {
            page_id: p.target.page_id,
            version: p.target.version,
            kind: match p.terms.service {
                Service::Booking { .. } => "booking",
                Service::Application {} => "application",
                Service::Survey {} => "survey",
                Service::Vote { .. } => "vote",
                Service::Order {} => "order",
            },
        }
    }
}

impl Sim {
    /// Does not read arbitrary pages, expose a participant, or confirm an
    /// action. The full source is checked again when the target form opens.
    pub fn forms_linked_to(&self, pin: &EditionPin<'_>) -> Result<Vec<FormPointer>> {
        ensure!(
            key(pin.world_id)
                && [pin.site_id, pin.page_id, pin.version]
                    .iter()
                    .all(|n| (1..=MAX as u64).contains(n))
                && (1..=MAX).contains(&pin.published_seq),
            "invalid edition"
        );
        let w = &self.world;
        let conn = self.store.forms_connection()?;
        let head = (w.journal_revision, w.now.0);
        ensure!(journal::snapshot(conn)? == head, "stale save");
        let pointers = w
            .forms
            .0
            .get(pin.world_id)
            .into_iter()
            .flat_map(|s| s.pages.values())
            .filter(|p| {
                !p.closed
                    && p.terms
                        .source
                        .as_ref()
                        .is_some_and(|source| pin.matches(source))
                    && available(w, p.target.owner_id, w.now)
                    && p.terms.valid(w.now.0)
                    && source_available(w, pin.world_id, p.target.owner_id, &p.terms, w.now)
            })
            .take(32)
            .map(FormPointer::from)
            .collect();
        ensure!(
            journal::snapshot(conn)? == head,
            "world changed during read"
        );
        Ok(pointers)
    }
}
