//! Joint build only. Reading the current edition at the event minute also
//! works during replay, before Sim::open_saved installs the final clock.
use super::*;
use crate::{forms, policy as p};

struct Live<'a> {
    w: &'a World,
    world: &'a str,
    at: SimTime,
    bound: &'a forms::Target,
    terms: &'a forms::Terms,
}

impl p::Source for Live<'_> {
    fn head(&self) -> Option<p::Head<'_>> {
        Some(p::Head {
            world_id: self.world,
            revision: self.w.journal_revision.try_into().ok()?,
            at_minute: self.at.0,
        })
    }
    fn resolve(&self, lookup: p::Lookup<'_>) -> Option<p::Entry> {
        let x = self.bound;
        if !self.w.builder.belongs(self.world)
            || x.world_id != self.world
            || lookup.target.id != x.page_id
            || lookup.target.kind != p::Kind::Page
        {
            return None;
        }
        let page = self.w.builder.pages.get(&x.page_id)?;
        if x.owner_id != page.owner_id
            || !page.available(self.w, self.world, self.at)
            || x.site_id != page.site_id
            || x.version != page.version()
            || x.version < page.first_visible
        {
            return None;
        }
        let e = page.edition(x.version)?;
        let content = &e.draft.content;
        if e.published_seq != x.published_seq || self.terms.title != content.title {
            return None;
        }
        let prices: Vec<_> = content
            .blocks
            .iter()
            .filter_map(|b| {
                if let Block::Product { amount_minor, .. } = b {
                    Some(*amount_minor)
                } else {
                    None
                }
            })
            .collect();
        let slots: Vec<_> = content
            .blocks
            .iter()
            .filter_map(|b| {
                if let Block::Schedule {
                    start_minute,
                    duration_minutes,
                    ..
                } = b
                {
                    Some((*start_minute, *duration_minutes))
                } else {
                    None
                }
            })
            .collect();
        match &self.terms.service {
            forms::Service::Booking {
                start_minute,
                duration_minutes,
            } => {
                if slots != [(*start_minute, *duration_minutes)]
                    || !(prices == [self.terms.unit_minor]
                        || prices.is_empty() && self.terms.unit_minor == 0)
                {
                    return None;
                }
            }
            forms::Service::Order {} if prices != [self.terms.unit_minor] => return None,
            _ => {}
        }
        Some(p::Entry {
            target: p::Target {
                world_id: self.world.into(),
                kind: p::Kind::Page,
                id: x.page_id,
                version: Some(x.version),
                app_id: None,
            },
            created_minute: e.at_minute,
            expires_minute: None,
            rights: p::Rights {
                readable: true,
                ..Default::default()
            },
            text: content.title.clone(),
            count: None,
            origin: None,
        })
    }
}
pub(crate) fn source_available(
    w: &World,
    world: &str,
    owner: u32,
    terms: &forms::Terms,
    at: SimTime,
) -> bool {
    let Some(bound) = &terms.source else {
        return true;
    };
    if owner != bound.owner_id {
        return false;
    }
    let src = Live {
        w,
        world,
        at,
        bound,
        terms,
    };
    let key = p::Target {
        world_id: world.into(),
        kind: p::Kind::Page,
        id: bound.page_id,
        version: Some(bound.version),
        app_id: None,
    };
    p::Policy::new(Some(&src), p::Viewer::Observer)
        .decide(p::Action::Open, &key)
        .allowed
}
