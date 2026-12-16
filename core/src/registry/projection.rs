use super::*;

pub struct Directory<'a> {
    pub(super) world: &'a World,
    pub(super) world_id: &'a str,
    pub(super) actor: Option<u32>,
}

/// Only public output fields. Author, employee list, offer, closed name and
/// unpublished account metadata are not part of any directory response.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Card {
    pub target: ObjectRef,
    pub name: String,
    #[serde(flatten, skip_serializing_if = "Option::is_none")]
    pub owner: Option<Owner>,
    #[serde(flatten)]
    pub details: Details,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Details {
    App {
        app_id: u64,
        service_key: String,
        status: &'static str,
        capabilities: Vec<String>,
    },
    Site {
        site_id: u64,
        #[serde(skip_serializing_if = "Option::is_none")]
        app_id: Option<u64>,
        domains: Vec<Domain>,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Domain {
    pub target: ObjectRef,
    pub name: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum Resolution {
    Open { card: Card },
    Archived,
    Unavailable,
}

/// Obtain this grant anew from the trusted #81/#94 projection, never from
/// client JSON or a private account table. No grant (including a public
/// handle with a hidden owner) means there is no searchable relationship.
pub struct PublicLink {
    pub account: ObjectRef,
    pub app: ObjectRef,
    pub handle: String,
    pub owner: Owner,
}

#[derive(Debug, Serialize)]
pub struct PublicMatches {
    pub account: ObjectRef,
    pub app: ObjectRef,
    pub handle: String,
    pub objects: Vec<Card>,
}

impl Directory<'_> {
    fn visible(&self, a: &Asset) -> bool {
        a.is_public() && a.controller(self.world).is_some()
    }

    fn card(&self, a: &Asset) -> Card {
        let target = a.reference(self.world_id);
        let details = match &a.source {
            Source::Work { .. } => Details::App {
                app_id: a.id,
                service_key: format!("work_{}", a.id),
                status: "prototype",
                capabilities: vec![],
            },
            Source::Site {
                app_id, domains, ..
            } => Details::Site {
                site_id: a.id,
                app_id: app_id.filter(|id| {
                    self.world.registry.assets.get(id).is_some_and(|p| {
                        self.visible(p)
                            && p.owner == a.owner
                            && p.visibility == Visibility::PublicWithOwner
                            && a.visibility == Visibility::PublicWithOwner
                    })
                }),
                domains: domains
                    .iter()
                    .map(|(&id, name)| Domain {
                        target: ObjectRef {
                            kind: Kind::Domain,
                            id,
                            ..target.clone()
                        },
                        name: name.clone(),
                    })
                    .collect(),
            },
        };
        Card {
            target,
            name: a.name.clone(),
            owner: (a.visibility == Visibility::PublicWithOwner).then_some(a.owner),
            details,
        }
    }

    pub fn resolve(&self, key: &ObjectRef) -> Resolution {
        let index = &self.world.registry;
        if !key.valid_in(self.world_id) {
            return Resolution::Unavailable;
        }
        let a = match key.kind {
            Kind::Domain => index
                .domain_sites
                .get(&key.id)
                .and_then(|id| index.assets.get(id)),
            Kind::Site | Kind::App => index.assets.get(&key.id).filter(|a| key.kind == a.kind()),
            _ => None,
        };
        let Some(a) = a.filter(|a| a.is_public()) else {
            return Resolution::Unavailable;
        };
        if !self.visible(a) || key.version.is_some_and(|v| v != a.version) {
            return Resolution::Archived;
        }
        Resolution::Open { card: self.card(a) }
    }

    pub fn domain(&self, name: &str) -> Resolution {
        let Ok(name) = domain(name) else {
            return Resolution::Unavailable;
        };
        let Some(&id) = self.world.registry.names.get(&name) else {
            return Resolution::Unavailable;
        };
        self.resolve(&ObjectRef {
            kind: Kind::Domain,
            id,
            version: None,
            world_id: self.world_id.into(),
        })
    }

    pub fn by_name(&self, query: &str) -> Vec<Card> {
        let name = query.trim().to_lowercase();
        self.world
            .registry
            .assets
            .values()
            .filter(|a| self.visible(a) && a.name.to_lowercase() == name)
            .map(|a| self.card(a))
            .collect()
    }

    pub fn by_owner(&self, owner: Owner) -> Vec<Card> {
        self.world
            .registry
            .assets
            .values()
            .filter(|a| {
                self.visible(a) && a.visibility == Visibility::PublicWithOwner && a.owner == owner
            })
            .map(|a| self.card(a))
            .collect()
    }

    pub fn by_account(
        &self,
        key: &ObjectRef,
        grant: impl FnOnce(&ObjectRef) -> Option<PublicLink>,
    ) -> Option<PublicMatches> {
        if key.kind != Kind::Account || !key.valid_in(self.world_id) {
            return None;
        }
        let link = grant(key)?;
        if link.account != *key
            || !link.app.valid_in(self.world_id)
            || link.app.kind != Kind::App
            || title(&link.handle).is_err()
        {
            return None;
        }
        let objects = self.by_owner(link.owner);
        (!objects.is_empty()).then_some(PublicMatches {
            account: link.account,
            app: link.app,
            handle: link.handle,
            objects,
        })
    }

    /// The private control panel exposes current version handles, not a
    /// directory listing of other people's drafts.
    pub fn editable(&self) -> Vec<ObjectRef> {
        let Some(who) = self.actor else {
            return vec![];
        };
        if !self.world.residents.get(&who).is_some_and(|r| r.alive) {
            return vec![];
        }
        self.world
            .registry
            .assets
            .values()
            .filter(|a| {
                a.controller(self.world).is_some_and(|id| {
                    id == who || matches!(a.source,Source::Site{editor:Some(x),..} if x==who)
                })
            })
            .map(|a| a.reference(self.world_id))
            .collect()
    }

    pub fn offer(&self, key: &ObjectRef) -> Option<i64> {
        let who = self.actor?;
        let a = self.world.registry.assets.get(&key.id)?;
        if !key.valid_in(self.world_id)
            || !self.visible(a)
            || key.kind != a.kind()
            || key.version != Some(a.version)
            || !self.world.residents.get(&who).is_some_and(|r| r.alive)
        {
            return None;
        }
        let terms = a.offer.as_ref().filter(|t| t.world_id == self.world_id)?;
        (who == terms.buyer || Some(who) == a.controller(self.world)).then_some(terms.amount_minor)
    }
}
