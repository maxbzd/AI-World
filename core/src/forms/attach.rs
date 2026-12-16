//! Native, owner-only attachment of existing forms to public builder editions.
use super::*;
use crate::sim::Sim;
use anyhow::{Result, ensure};

#[derive(Debug, Serialize)]
pub struct AttachmentOption {
    target: Target,
    title: String,
    kind: &'static str,
    unit_minor: i64,
}

#[derive(Debug, Serialize)]
pub struct AttachmentOptions {
    world_id: String,
    revision: i64,
    minute: i64,
    source: Target,
    options: Vec<AttachmentOption>,
}

impl Scope {
    /// Run the same check at option display, commit and journal replay. The
    /// caller cannot supply a new Terms value or a different form owner.
    pub(super) fn check_attach(
        &self,
        w: &World,
        world: &str,
        actor: u32,
        target: &Target,
        source: &Target,
        at: SimTime,
    ) -> std::result::Result<(), Reason> {
        if target.world_id != world
            || source.world_id != world
            || target.owner_id != actor
            || source.owner_id != actor
        {
            return Err(Reason::Unavailable);
        }
        if [source.site_id, source.page_id, source.version]
            .iter()
            .any(|n| !(1..=MAX as u64).contains(n))
            || !(1..=w.journal_revision).contains(&source.published_seq)
            || target.version >= MAX as u64
        {
            return Err(Reason::Invalid);
        }
        let page = self.current(target)?;
        if !page.terms.valid(at.0) {
            return Err(Reason::Expired);
        }
        if let Some(old) = &page.terms.source {
            if old == source {
                return Err(Reason::Duplicate);
            }
            if (old.site_id, old.page_id, old.owner_id, &old.world_id)
                != (
                    source.site_id,
                    source.page_id,
                    source.owner_id,
                    &source.world_id,
                )
            {
                return Err(Reason::Unavailable);
            }
            if old.version >= source.version || old.published_seq >= source.published_seq {
                return Err(Reason::Stale);
            }
        }
        let mut terms = page.terms.clone();
        terms.source = Some(source.clone());
        if !source_available(w, world, actor, &terms, at) {
            return Err(Reason::Unavailable);
        }
        Ok(())
    }
}

impl Sim {
    /// An owner projection, not a reusable authorization. Never emit entries
    /// (including votes) or a list of other residents' forms.
    pub fn forms_attachment_options(
        &self,
        access: Access<'_>,
        source: Target,
    ) -> Result<AttachmentOptions> {
        let Some((world, Some(actor), true)) = access.scope() else {
            anyhow::bail!("attachments unavailable");
        };
        let w = &self.world;
        ensure!(
            world == source.world_id && key(world) && available(w, actor, w.now),
            "attachments unavailable"
        );
        let conn = self.store.forms_connection()?;
        let head = (w.journal_revision, w.now.0);
        ensure!(journal::snapshot(conn)? == head, "stale save");
        let mut options = Vec::new();
        if let Some(s) = w.forms.0.get(world) {
            for p in s.pages.values().filter(|p| p.target.owner_id == actor) {
                if s.check_attach(w, world, actor, &p.target, &source, w.now)
                    .is_ok()
                {
                    options.push(AttachmentOption {
                        target: p.target.clone(),
                        title: p.terms.title.clone(),
                        kind: p.terms.service.kind(),
                        unit_minor: p.terms.unit_minor,
                    });
                    if options.len() == 32 {
                        break;
                    }
                }
            }
        }
        ensure!(
            journal::snapshot(conn)? == head,
            "world changed during read"
        );
        Ok(AttachmentOptions {
            world_id: world.to_owned(),
            revision: head.0,
            minute: head.1,
            source,
            options,
        })
    }
}
