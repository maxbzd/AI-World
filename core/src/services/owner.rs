//! Closed-world owner entry point. No network, silent automatic deliveries, or paid calls.
use super::*;
use crate::{events::Event, pack::Pack, rng::fnv1a, store::Store};
use std::{
    path::{Path, PathBuf},
    time::UNIX_EPOCH,
};
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub request_id: String,
    pub op: Op,
}
#[derive(Debug, Serialize)]
pub struct Reply {
    pub status: &'static str,
    pub event: Option<i64>,
    pub revision: i64,
}
#[derive(Debug, Serialize)]
pub struct Card {
    pub id: i64,
    pub endpoint: i64,
    pub kind: Kind,
    pub title: String,
    pub minute: i64,
}
#[derive(Debug, Serialize)]
pub struct Desk {
    pub world_id: String,
    pub actor: u32,
    pub revision: i64,
    pub now: i64,
    pub endpoints: Vec<(i64, String)>,
    pub links: Vec<(i64, u32, Spec, bool, bool)>,
    pub cards: Vec<Card>,
    /// Owner's live native source references, never the contents of another resident's agenda.
    pub sources: Vec<Source>,
}
pub struct Owner<'a> {
    db: PathBuf,
    pack: &'a Pack,
    actor: u32,
    scope: String,
}
fn scope(p: &Path) -> Result<String> {
    let p = p.canonicalize()?;
    let b = p
        .metadata()?
        .created()?
        .duration_since(UNIX_EPOCH)?
        .as_nanos();
    Ok(format!(
        "s{:016x}-{b:x}",
        fnv1a(p.as_os_str().as_encoded_bytes())
    ))
}
impl<'a> Owner<'a> {
    pub fn open(db: &Path, pack: &'a Pack, actor: u32, enabled: bool) -> Result<Self> {
        ensure!(enabled, "Disabled");
        let db = db.canonicalize()?;
        Ok(Self {
            scope: scope(&db)?,
            db,
            pack,
            actor,
        })
    }
    fn with<T>(&self, f: impl FnOnce(&Store, &World, i64) -> Result<T>) -> Result<T> {
        ensure!(scope(&self.db)? == self.scope, "WorldChanged");
        let s = Store::open(&self.db)?;
        s.begin()?;
        ensure!(
            s.meta_get("studio")?.as_deref() != Some("pending"),
            "DraftWorld"
        );
        let mut check = s.saved_replay()?;
        let mut world = World::default();
        let mut rev = 0;
        s.visit_events(|seq, t, ev| {
            if let Event::WorldCreated { pack_hash, .. } = &ev {
                ensure!(*pack_hash == self.pack.hash, "WrongPack");
            }
            check.apply(&mut world, seq, t, &ev)?;
            rev = seq;
            Ok(())
        })?;
        check.finish(&mut world)?;
        ensure!(live(&world, self.actor), "Unavailable");
        let result = f(&s, &world, rev)?;
        ensure!(scope(&self.db)? == self.scope, "WorldChanged");
        s.commit()?;
        Ok(result)
    }
    /// Only principals named in THAT historical version see its configuration.
    /// Never includes source materials and never returns a reusable grant.
    pub fn history(&self, link: i64, version: u32) -> Result<serde_json::Value> {
        self.with(|_,w,_|{
            let b=&w.services;
            let (seq,spec)=b.versions.get(&(link,version)).context("Unavailable")?;
            ensure!([spec.from,spec.to].into_iter().any(|e|b.who(e).ok()==Some(self.actor)),"Unavailable");
            let r=b.links.get(&link).context("Unavailable")?;
            Ok(serde_json::json!({"link":link,"version":version,"source_event":seq,"spec":spec,"current":!r.retired && r.version==version}))
        })
    }
    /// Keyset pages for each collection (seq is stable), bounded response.
    pub fn desk(&self, after: i64) -> Result<Desk> {
        self.with(|_, w, revision| {
            let b = &w.services;
            let start = after.checked_add(1).context("InvalidCursor")?;
            ensure!(after >= 0, "InvalidCursor");
            let endpoints = b
                .endpoints
                .range(start..)
                .filter(|(_, e)| e.0 == self.actor)
                .take(32)
                .map(|(&id, e)| (id, e.1.clone()))
                .collect();
            let links = b
                .links
                .range(start..)
                .filter(|(_, r)| {
                    [r.spec.from, r.spec.to]
                        .into_iter()
                        .any(|e| b.who(e).ok() == Some(self.actor))
                })
                .take(32)
                .map(|(&id, r)| {
                    (
                        id,
                        r.version,
                        r.spec.clone(),
                        r.approval.is_some(),
                        r.retired,
                    )
                })
                .collect();
            let cards = b
                .objects
                .range(start..)
                .filter_map(|(&id, o)| {
                    if b.who(o.endpoint).ok() != Some(self.actor) {
                        return None;
                    }
                    let (title, minute, _, _) = b.resolve(w, w.now, id, false).ok()?;
                    Some(Card {
                        id,
                        endpoint: o.endpoint,
                        kind: o.kind,
                        title,
                        minute,
                    })
                })
                .take(32)
                .collect();
            let mut sources = Vec::new();
            if let Some(agenda) = w.agendas.get(&self.actor) {
                for p in &agenda.active {
                    let source = Source::Plan {
                        plan: p.id,
                        due: p.due.0,
                        steps: p.steps,
                    };
                    if source.fields(w, self.actor, w.now).is_some() {
                        sources.push(source);
                    }
                }
            }
            for work in w.residents[&self.actor]
                .works
                .iter()
                .filter(|x| x.published.is_some_and(|t| t <= w.now))
                .rev()
                .take(32)
            {
                sources.push(Source::Work {
                    work: work.id,
                    published: work.published.unwrap().0,
                });
            }
            Ok(Desk {
                sources,
                world_id: self.scope.clone(),
                actor: self.actor,
                revision,
                now: w.now.0,
                endpoints,
                links,
                cards,
            })
        })
    }
    pub fn submit(&self, req: Request, confirm: bool) -> Result<Reply> {
        self.with(|s, w, rev| {
            ensure!(
                req.world_id == self.scope && req.actor == self.actor,
                "WrongContext"
            );
            if let Some((id, minute, op)) =
                w.services.seen.get(&(self.actor, req.request_id.clone()))
            {
                // Never return the original payload or re-grant access on an acknowledgement retry.
                ensure!(
                    op == &req.op
                        && req.expected_revision == id - 1
                        && req.expected_minute == *minute,
                    "Conflict"
                );
                return Ok(Reply {
                    status: "PreviouslyApplied",
                    event: Some(*id),
                    revision: rev,
                });
            }
            ensure!(
                req.expected_revision == rev && req.expected_minute == w.now.0,
                "StaleRevision"
            );
            let mut r = Record {
                checksum: 0,
                seq: rev.checked_add(1).context("SequenceExhausted")?,
                actor: self.actor,
                key: req.request_id,
                op: req.op,
            };
            r.checksum = r.checksum(w.now)?;
            check(w, r.seq, w.now, &r)?;
            if !confirm {
                return Ok(Reply {
                    status: "Preview",
                    event: None,
                    revision: rev,
                });
            }
            let seq = s.append(w.now, &Event::ServiceTransferV1 { record: r })?;
            ensure!(seq == rev + 1, "StaleRevision");
            Ok(Reply {
                status: "Applied",
                event: Some(seq),
                revision: seq,
            })
        })
    }
}
