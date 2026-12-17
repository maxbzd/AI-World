use super::{
    rules::{Context as Scope, person},
    *,
};
use crate::{
    events::Event,
    judge::Judge,
    mind::{Brain, CacheMode, DecisionContext},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    store::Store,
};
use anyhow::{Result, ensure};
use std::{
    path::{Path, PathBuf},
    time::UNIX_EPOCH,
};

#[derive(Debug, Serialize)]
pub struct Step {
    pub route: Route,
    pub minutes: i64,
    pub available: bool,
    pub reason: Option<&'static str>,
}
#[derive(Debug, Serialize)]
pub struct Card {
    pub target: Target,
    pub name: String,
    pub local_city: bool,
    pub owner: bool,
    pub slots: Vec<Slot>,
    pub my_role: Option<String>,
    pub my_units: Option<u16>,
    pub steps: Vec<Step>,
}
#[derive(Debug, Serialize)]
pub struct Desk {
    pub world_id: String,
    pub actor: u32,
    pub revision: i64,
    pub now_minute: i64,
    pub cards: Vec<Card>,
    pub more: bool,
}
#[derive(Debug, Serialize)]
pub struct Reply {
    pub accepted: bool,
    pub reason: &'static str,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub target: Option<Target>,
}
impl Reply {
    fn reject(reason: &'static str, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            revision,
            event_refs: vec![],
            cost_minutes: 0,
            amount_minor: 0,
            target: None,
        }
    }
    fn receipt(req: &Request, revision: i64, minutes: i64, replayed: bool) -> Self {
        let first = req.expected_revision + 1;
        let mut target = req.intent.target().unwrap_or(Target {
            workflow_id: first,
            version: 1,
        });
        if matches!(req.intent, Intent::Revise { .. }) {
            target.version += 1;
        }
        let mut ids = vec![first];
        if matches!(req.intent, Intent::Run { .. }) {
            ids.push(first + 1);
        }
        Self {
            accepted: true,
            reason: if replayed { "Replayed" } else { "Applied" },
            revision,
            event_refs: ids,
            cost_minutes: minutes,
            amount_minor: 0,
            target: Some(target),
        }
    }
}

/// A local stale-copy guard, not a password. A copied/moved world's old
/// request is never silently applicable, even with the same seed and clock.
fn address(p: &Path) -> Result<String> {
    let path = p.canonicalize()?;
    let meta = path.metadata()?;
    let created = meta.created()?.duration_since(UNIX_EPOCH)?.as_nanos();
    Ok(format!(
        "c{:016x}-{created:x}",
        fnv1a(path.as_os_str().as_encoded_bytes())
    ))
}

/// Only the selected resident's current R6 state, on the owner's copy.
/// No private commitments, names or dossiers of other participants.
#[derive(Debug, Serialize)]
pub struct SelfView {
    pub actor: u32,
    pub revision: i64,
    pub now_minute: i64,
    pub body: crate::model::Body,
    pub cash_minor: i64,
    pub languages: std::collections::BTreeMap<String, f32>,
    pub plan_ids: Vec<u32>,
}

pub struct Owner<'a> {
    db: PathBuf,
    pack: &'a Pack,
    actor: u32,
    world_id: String,
    host: &'a dyn Host,
}

impl<'a> Owner<'a> {
    pub fn open(db: &Path, pack: &'a Pack, actor: u32, enabled: bool) -> Result<Self> {
        Self::with_host(db, pack, actor, enabled, &Standalone)
    }
    /// Only a trusted integration may provide host code. No JSON flag or
    /// unverified external capability enables the linked action.
    pub fn with_host(
        db: &Path,
        pack: &'a Pack,
        actor: u32,
        enabled: bool,
        host: &'a dyn Host,
    ) -> Result<Self> {
        ensure!(enabled, "Disabled");
        let db = db.canonicalize()?;
        Ok(Self {
            world_id: address(&db)?,
            db,
            pack,
            actor,
            host,
        })
    }

    fn snapshot<T>(&self, f: impl FnOnce(&Store, Scope<'_>, Book, i64) -> Result<T>) -> Result<T> {
        ensure!(self.world_id == address(&self.db)?, "World changed");
        let store = Store::open(&self.db)?;
        store.begin()?;
        ensure!(
            store.meta_get("studio")?.as_deref() != Some("pending"),
            "Draft world"
        );
        let mut check = store.saved_replay()?;
        let now = store
            .meta_get("now")?
            .ok_or_else(|| anyhow::anyhow!("Missing clock"))?
            .parse()?;
        check.composer.inspect = Some((self.actor, now));
        let mut w = World::default();
        let mut rev = 0;
        store.visit_events(|seq, t, e| {
            if let Event::WorldCreated { pack_hash, .. } = &e {
                ensure!(*pack_hash == self.pack.hash, "Pack mismatch");
            }
            check.apply(&mut w, seq, t, &e)?;
            rev = seq;
            Ok(())
        })?;
        check.composer.finish()?;
        let book = std::mem::take(&mut check.composer);
        check.finish(&mut w)?;
        ensure!(self.world_id == address(&self.db)?, "World changed");
        w.price_level = self.pack.inflation_at(w.now);
        let out = f(
            &store,
            Scope {
                w: &w,
                t: w.now,
                host: Some(self.host),
            },
            book,
            rev,
        )?;
        ensure!(self.world_id == address(&self.db)?, "World changed");
        store.commit()?;
        Ok(out)
    }

    pub fn personal(&self) -> Result<SelfView> {
        self.snapshot(|_, c, _, revision| {
            let actor = self.actor;
            let p = person(c.w, actor, c.t).map_err(anyhow::Error::msg)?;
            Ok(SelfView {
                actor,
                revision,
                now_minute: c.t.0,
                body: p.body,
                cash_minor: p.cash_minor,
                languages: p.languages.clone(),
                plan_ids: c
                    .w
                    .agendas
                    .get(&actor)
                    .into_iter()
                    .flat_map(|a| a.active.iter().map(|p| p.id))
                    .collect(),
            })
        })
    }

    /// A small, offline resident policy. This produces declarative data only;
    /// it cannot publish, enroll a neighbour or spend time by itself.
    pub fn proposal(&self) -> Result<Spec> {
        self.snapshot(|_, c, _, _| {
            let p = person(c.w, self.actor, c.t).map_err(anyhow::Error::msg)?;
            let mut needs = vec![Need {
                role: "peer".into(),
                people: if p.traits.extraversion > 0.60 { 3 } else { 2 },
                units: 1,
            }];
            let mut slots = vec![Slot {
                role: "peer".into(),
                limit: 1,
                founder_only: false,
            }];
            if p.traits.conscientiousness > 0.50 {
                slots.push(Slot {
                    role: "host".into(),
                    limit: 1,
                    founder_only: true,
                });
                needs.push(Need {
                    role: "host".into(),
                    people: 1,
                    units: 1,
                });
            }
            let mut choices = vec![
                (100.0 - p.body.energy, "Перерыв", Output::Rest {}),
                (100.0 - p.body.fitness, "Разминка", Output::Exercise {}),
            ];
            if let Some((code, level)) = p
                .languages
                .iter()
                .filter(|(k, v)| {
                    matches!(
                        k.as_str(),
                        "pl" | "de" | "en" | "uk" | "fr" | "es" | "pt" | "it"
                    ) && **v < 0.9
                })
                .min_by(|a, b| a.1.total_cmp(b.1))
            {
                choices.push((
                    90.0 * (1.0 - level) * p.traits.openness,
                    "Практика",
                    Output::Language { code: code.clone() },
                ));
            }
            choices.sort_by(|a, b| b.0.total_cmp(&a.0));
            let alternatives = if p.traits.openness >= 0.55 { 2 } else { 1 };
            let name = choices[0].1.to_string();
            let routes = choices
                .into_iter()
                .take(alternatives)
                .enumerate()
                .map(|(i, (_, _, output))| Route {
                    key: format!("slot{}", i + 1),
                    for_role: "peer".into(),
                    needs: needs.clone(),
                    window: Window {
                        weekdays: if p.profession.is_some() {
                            vec![5, 6]
                        } else {
                            (0..7).collect()
                        },
                        from: if i == 0 { 1080 } else { 480 },
                        until: if i == 0 { 1380 } else { 720 },
                    },
                    output,
                })
                .collect();
            let spec = Spec {
                name,
                local_city: p.traits.extraversion > 0.7,
                slots,
                routes,
            };
            spec.validate().map_err(anyhow::Error::msg)?;
            Ok(spec)
        })
    }

    pub fn desk(&self, after: i64) -> Result<Desk> {
        self.snapshot(|_, c, book, revision| {
            let actor = self.actor;
            ensure!(person(c.w, actor, c.t).is_ok(), "Unavailable");
            let mut cards = Vec::new();
            let mut more = false;
            for s in book
                .catalog
                .values()
                .filter(|s| s.target.workflow_id > after && c.admits(s, actor))
            {
                if cards.len() == 16 {
                    more = true;
                    break;
                }
                let mine = s.pledges.get(&actor);
                let steps = s
                    .spec
                    .routes
                    .iter()
                    .map(|r| {
                        let reason = book.effect(&c, s, actor, r, None).err();
                        Step {
                            route: r.clone(),
                            minutes: r.output.minutes(),
                            available: reason.is_none(),
                            reason,
                        }
                    })
                    .collect();
                cards.push(Card {
                    target: s.target,
                    name: s.spec.name.clone(),
                    local_city: s.spec.local_city,
                    owner: actor == s.owner,
                    slots: s.spec.slots.clone(),
                    my_role: mine.map(|p| p.role.clone()),
                    my_units: mine.map(|p| p.units),
                    steps,
                });
            }
            Ok(Desk {
                world_id: self.world_id.clone(),
                actor,
                revision,
                now_minute: c.t.0,
                cards,
                more,
            })
        })
    }

    pub fn submit(&self, req: Request) -> Result<Reply> {
        self.snapshot(|store, c, book, rev| {
            if req.actor != self.actor
                || req.world_id != self.world_id
                || person(c.w, self.actor, c.t).is_err()
            {
                return Ok(Reply::reject("Unavailable", rev));
            }
            if let Some(old) = book.history.get(&(req.actor, req.request_id.clone())) {
                if old.request != req {
                    return Ok(Reply::reject("Conflict", rev));
                }
                // A receipt carries only the actor's own operation refs, not
                // a content preview or permission to use that edition again.
                return Ok(Reply::receipt(&req, rev, 0, true));
            }
            let first = rev
                .checked_add(1)
                .ok_or_else(|| anyhow::anyhow!("World full"))?;
            let effect = match book.check(&c, &req, first, None) {
                Ok(x) => x,
                Err(reason) => return Ok(Reply::reject(reason, rev)),
            };
            let (action, sources, minutes) = if let Some(e) = effect {
                // A single whitelisted native primitive, never a fallback
                // to model planning or an application-specified delta.
                let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
                let judge = Judge {
                    pack: self.pack,
                    brain: &brain,
                    store,
                };
                let prim = e.output.primitive();
                let actions = judge.resolve(
                    c.w,
                    self.actor,
                    MARKER,
                    std::slice::from_ref(&prim),
                    c.t,
                    &DecisionContext::default(),
                )?;
                if actions.len() != 1
                    || !actions[0].ok
                    || actions[0].primitive != prim
                    || actions[0].minutes != e.output.minutes()
                {
                    return Ok(Reply::reject("JudgeRejected", rev));
                }
                (
                    Some(Event::ActionResolved {
                        id: self.actor,
                        intent: MARKER.to_owned(),
                        actions,
                    }),
                    e.sources,
                    e.output.minutes(),
                )
            } else {
                (None, Vec::new(), 0)
            };
            let action_checksum = action
                .as_ref()
                .map(|e| serde_json::to_vec(e).map(|bytes| fnv1a(&bytes)))
                .transpose()?;
            let last = first + i64::from(action.is_some());
            let reply = Reply::receipt(&req, last, minutes, false);
            let mut record = Record {
                request: req,
                action_checksum,
                sources,
                checksum: 0,
            };
            record.checksum = record.checksum()?;
            let event = Event::ComposerV1 {
                record: Box::new(record),
            };
            // Validate precisely the pair about to be saved, not just a
            // prediction. An exception or stale SQLite snapshot rolls it back.
            let mut next = book;
            next.observe(c.w, first, c.t, &event)?;
            if let Some(ev) = &action {
                next.observe(c.w, last, c.t, ev)?;
            }
            next.finish()?;
            ensure!(store.append(c.t, &event)? == first, "Stale sequence");
            if let Some(ev) = action {
                ensure!(store.append(c.t, &ev)? == last, "Stale result");
            }
            Ok(reply)
        })
    }
}
