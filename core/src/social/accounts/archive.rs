//! An opt-in, rebuildable index over actual R6 deltas, including older posts
//! evicted from World.posts. No new journal rows and no seven-way fan-out.
use super::*;
use crate::model::Delta;

#[derive(Clone, Debug, Default)]
pub(super) struct Session {
    pub id: String,
    pub archive: BTreeMap<Id, Node>,
}

impl Session {
    fn author(&mut self, who: ResidentId) -> &mut Node {
        let id = historical_id(who);
        self.archive.entry(id).or_insert_with(|| {
            Node::new(
                id,
                HISTORY,
                Owner::Resident,
                who,
                Details {
                    handle: format!("r6_{who}"),
                    display_name: String::new(),
                    bio: String::new(),
                    visibility: Visibility::Public,
                    disclose_owner: true,
                },
                None,
            )
        })
    }
    fn index(&mut self, seq: Id, at: SimTime, who: ResidentId, delta: &Delta) {
        let edge = Edge { seq, minute: at.0 };
        match delta {
            Delta::Post {
                id,
                text,
                likes,
                comments,
                ..
            } => {
                self.author(who).posts.insert(
                    *id,
                    Material {
                        post_id: *id,
                        app_id: HISTORY,
                        account_id: historical_id(who),
                        created_minute: at.0,
                        visibility: Visibility::Public,
                        format: Format::ShortText,
                        text: text.clone(),
                        expires_minute: None,
                        origin_post_id: None,
                        estimated_likes: Some(*likes),
                        estimated_comments: Some(*comments),
                    },
                );
            }
            Delta::Follow { target } => {
                self.author(who)
                    .outgoing
                    .entry(historical_id(*target))
                    .or_insert(edge);
                self.author(*target)
                    .incoming
                    .entry(historical_id(who))
                    .or_insert(edge);
            }
            _ => {}
        }
    }
}

impl Registry {
    pub(crate) fn historical(&mut self, at: SimTime, who: ResidentId, delta: &Delta) {
        if let Some(s) = self.session.as_mut() {
            s.index(self.revision, at, who, delta);
        }
    }
}

impl Sim {
    /// Explicit and reversible. The supplied ID belongs to the authenticated
    /// save session, not to a request, the RNG seed or the localized title.
    pub fn configure_social(&mut self, world_id: Option<&str>) -> Result<()> {
        self.world.social_registry.session = None;
        let Some(id) = world_id else { return Ok(()) };
        ensure!(token(id), "invalid save ID");
        ensure!(
            self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "unfinished studio roster"
        );
        let mut session = Box::new(Session {
            id: id.into(),
            ..Session::default()
        });
        // Pure V7 and untouched saves have no R6 history to reconstruct.
        // Avoid a second full decode of the log for these worlds.
        if self.world.posts.is_empty()
            && self
                .world
                .residents
                .values()
                .all(|r| r.following.is_empty())
        {
            ensure!(
                self.store
                    .social_head(self.world.social_registry.revision, self.world.now)?,
                "stale world"
            );
            self.world.social_registry.session = Some(session);
            return Ok(());
        }
        let mut seen = 0;
        self.store.visit_events(|seq, t, event| {
            seen += 1;
            ensure!(
                seq as Id == seen && seen <= self.world.social_registry.revision,
                "stale world"
            );
            let mut project = |effects: &[(ResidentId, Delta)]| {
                for (who, delta) in effects {
                    let Some(r) = self.world.residents.get(who) else {
                        continue;
                    };
                    if matches!(delta, Delta::Post { .. })
                        || matches!(delta,Delta::Follow{target} if r.following.contains(target))
                    {
                        session.index(seen, t, *who, delta);
                    }
                }
            };
            match event {
                Event::Effects { effects, .. } => project(&effects),
                Event::ActionResolved { actions, .. } => {
                    for action in actions {
                        project(&action.effects);
                    }
                }
                _ => {}
            }
            Ok(())
        })?;
        ensure!(
            seen == self.world.social_registry.revision
                && self.store.social_head(seen, self.world.now)?,
            "stale world"
        );
        self.world.social_registry.session = Some(session);
        Ok(())
    }
}
