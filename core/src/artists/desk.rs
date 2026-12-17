//! Trusted local owner only. Each submit opens the named existing database,
//! locks it, and reconstructs the same state a later save/open will see.
//! No separate state file, accounts, background scheduler or replayed charges.
use super::*;
use crate::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    replay::SavedReplay,
    rng::{fnv1a, mix},
    sim::Sim,
};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

pub struct Desk {
    db: PathBuf,
    enabled: bool,
}
pub struct Snapshot {
    pub stamp: Stamp,
    pub world: World,
}
impl Snapshot {
    /// Only material deliberately licensed for distribution. No draft,
    /// client identity, agreements, cash, contributions or balances.
    pub fn catalog(&self) -> Vec<Value> {
        self.world
            .artists
            .projects
            .iter()
            .filter_map(|(id, p)| {
                let release = p.release?;
                let (recording, mix) = p.recording.as_ref()?;
                let credits = p
                    .deal
                    .cast
                    .iter()
                    .map(|c| json!({"member":c.member,"roles":c.roles}))
                    .collect::<Vec<_>>();
                Some(json!({
                    "world_id":self.stamp.world_id, "project":id, "release":release,
                    "recording":recording, "studio":p.deal.studio, "title":p.deal.title,
                    "credits":credits, "mix":mix
                }))
            })
            .collect()
    }
    /// Not for API, search or public feed. The CLI requires an explicit
    /// local God mode; it is not an identity provider for multiplayer.
    pub fn owner_view(&self) -> Value {
        let w = &self.world;
        let evening = (19 * 60..=22 * 60 - SESSION).contains(&w.now.minute_of_day());
        let people = w
            .residents
            .values()
            .filter(|r| adult(w, r.id, w.now).is_ok())
            .map(|r| {
                let path = w.paths.get(&r.id);
                json!({
                    "id":r.id, "cash_minor":r.cash_minor,
                    "can_record":evening && schedule(w,r.id,w.now).is_ok(),
                    "employed":r.profession.is_some() || r.occupation.is_some(),
                    "last_session":path.and_then(|p|p.last_session),
                    "fatigue":path.map_or(0.,|p|p.fatigue)
                })
            })
            .collect::<Vec<_>>();
        // A missed appointment has no second timer or synthetic cancellation.
        // Compute its phase from the original slot and the R6 clock. Readiness
        // for review is not permission to publish: preview re-checks grants.
        let phases: BTreeMap<i64, &str> = w
            .artists
            .projects
            .iter()
            .map(|(&id, p)| {
                let stage = if p.release.is_some() {
                    "released"
                } else if p.cancelled.is_some() {
                    "cancelled"
                } else if p.recording.is_some() {
                    if w.now > p.deal.deadline {
                        "expired"
                    } else if w.now < p.deal.slot.plus_minutes(SESSION) {
                        "recording"
                    } else {
                        "awaiting_release_check"
                    }
                } else if w.now > p.deal.slot {
                    "missed"
                } else if p.signed.len() != p.deal.cast.len() {
                    "awaiting_signatures"
                } else {
                    "scheduled"
                };
                (id, stage)
            })
            .collect();
        json!({
            "mode":"local_owner", "currency":"UAH", "phases":phases, "stamp":self.stamp, "studios":w.artists.studios,
            "projects":w.artists.projects, "people":people, "catalog":self.catalog()
        })
    }
}
fn file_key(path: &Path, seed: u64) -> Result<String> {
    let path = path.canonicalize()?;
    let m = path.metadata()?;
    let created = m
        .created()
        .context("CreationTimeRequired")?
        .duration_since(UNIX_EPOCH)?
        .as_nanos();
    let name = path.to_str().context("NonUtf8WorldPath")?;
    // Distinguish copied saves, including identical worlds, without
    // exporting a local filename. Not a cryptographic authentication key.
    let key = fnv1a(format!("{seed}:{created}:{name}").as_bytes());
    Ok(format!("{key:016x}"))
}
fn load(c: &Connection, path: &Path) -> Result<Snapshot> {
    let state: Option<String> = c
        .query_row("SELECT value FROM meta WHERE key='studio'", [], |r| {
            r.get(0)
        })
        .optional()?;
    ensure!(state.as_deref() != Some("pending"), "StudioPending");
    let mut saved = SavedReplay::read(c)?;
    let mut w = World::default();
    let mut revision = 0i64;
    let mut digest = 0u64;
    let mut stmt = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = stmt.query([])?;
    while let Some(row) = rows.next()? {
        let seq: i64 = row.get(0)?;
        let t = SimTime(row.get(1)?);
        let kind: &str = row.get_ref(2)?.as_str()?;
        let payload = row.get_ref(4)?.as_str()?;
        let ev: Event = serde_json::from_str(payload)?;
        if let Event::ArtistsV1 { record } = &ev {
            ensure!(
                record.request.stamp.journal == format!("{digest:016x}"),
                "EditedHistory"
            );
            ensure!(
                row.get::<_, Option<i64>>(3)?.is_none(),
                "WrongArtistsSubject"
            );
        }
        ensure!(kind == ev.kind(), "WrongEventKind");
        saved.apply(&mut w, seq, t, &ev)?;
        digest = mix(
            mix(mix(digest, seq as u64), t.0 as u64),
            fnv1a(payload.as_bytes()),
        );
        revision = seq;
    }
    saved.finish(&mut w)?;
    let stamp = Stamp {
        world_id: file_key(path, w.seed)?,
        seed: w.seed,
        expected_revision: revision,
        expected_minute: w.now,
        journal: format!("{digest:016x}"),
    };
    Ok(Snapshot { stamp, world: w })
}
impl Desk {
    /// Host opts in explicitly. For local, offline copies only.
    pub fn new(db: impl Into<PathBuf>, enabled: bool) -> Self {
        Self {
            db: db.into(),
            enabled,
        }
    }
    pub fn read(&self) -> Result<Snapshot> {
        ensure!(self.enabled, "ArtistsOff");
        let mut c = Connection::open_with_flags(&self.db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let tx = c.transaction()?;
        let snapshot = load(&tx, &self.db)?;
        tx.commit()?;
        Ok(snapshot)
    }
    /// Dry-run checks the very same terms as confirmation. It never
    /// persists a reservation, payment, access grant or reading event.
    pub fn submit(&self, request: Request, confirm: bool) -> Result<Value> {
        ensure!(self.enabled, "ArtistsOff");
        ensure!(
            serde_json::to_vec(&request)?.len() <= 8192,
            "RequestTooLarge"
        );
        let flags = if confirm {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        };
        let mut c = Connection::open_with_flags(&self.db, flags)?;
        let tx = c.transaction_with_behavior(if confirm {
            TransactionBehavior::Immediate
        } else {
            TransactionBehavior::Deferred
        })?;
        let Snapshot { stamp, world: w } = load(&tx, &self.db)?;
        ensure!(request.stamp.world_id == stamp.world_id, "WrongWorld");
        let key = (request.stamp.world_id.clone(), request.request_id.clone());
        if let Some(old) = w.artists.receipts.get(&key) {
            ensure!(old.request == request, "RequestConflict");
            return Ok(
                json!({"status":"replayed","reason":"Replayed","amount_minor":0,"accepted":true,"seq":old.seq,"revision":stamp.expected_revision,
                "event_refs":[old.seq],"effect":old.effect,"cost_minutes":0,"new_transfers":[]}),
            );
        }
        ensure!(request.stamp == stamp, "Stale");
        let seq = stamp
            .expected_revision
            .checked_add(1)
            .context("RevisionOverflow")?;
        let t = stamp.expected_minute;
        let effect = w.artists.prepare(&w, t, seq, &request)?;
        let total_minutes = match &request.action {
            Action::Record { project } => {
                w.artists.projects[project].deal.cast.len() as i64 * SESSION
            }
            _ => 0,
        };
        let amount = effect.transfers.first().map_or(0, |d| -d.amount_minor);
        if !confirm {
            return Ok(
                json!({"status":"preview","reason":"AwaitingConfirmation","proposed_minor":amount,"amount_minor":0,"accepted":false,"revision":stamp.expected_revision,
                "event_refs":[],"effect":effect,"proposed_minutes":total_minutes,"cost_minutes":0,"new_transfers":[]}),
            );
        }
        let rec = Record {
            payload_version: 1,
            seq,
            request,
            effect: effect.clone(),
        };
        let ev = Event::ArtistsV1 {
            record: Box::new(rec),
        };
        let payload = serde_json::to_string(&ev)?;
        let n = tx.execute(
            "INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,NULL,?3)",
            params![t.0, ev.kind(), &payload],
        )?;
        ensure!(
            n == 1
                && tx.last_insert_rowid() == seq
                && file_key(&self.db, w.seed)? == stamp.world_id,
            "WriteConflict"
        );
        let stored:bool=tx.query_row("SELECT EXISTS (SELECT 1 FROM events WHERE seq=?1 AND kind=?2 AND t=?3 AND subject IS NULL AND payload=?4) AND (SELECT MAX(seq) FROM events)=?1",params![seq,ev.kind(),t.0,&payload],|row|row.get(0))?;
        ensure!(stored, "WriteNotPersisted");
        tx.commit()?;
        Ok(
            json!({"status":"applied","reason":"Applied","amount_minor":amount,"accepted":true,"seq":seq,"revision":seq,"event_refs":[seq],
            "effect":effect,"cost_minutes":total_minutes,"new_transfers":effect.transfers}),
        )
    }
    /// A convenience for an offline player between actions. This advances
    /// ALL of R6 using its mock scheduler, never a separate artistic clock.
    /// Keep within one native chunk; don't continue stale snapshots.
    pub fn advance(&self, stamp: &Stamp, to: SimTime, pack: Pack) -> Result<()> {
        ensure!(self.enabled, "ArtistsOff");
        let mut sim = Sim::open_saved(
            &self.db,
            pack,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        let now = sim.world.now;
        ensure!(
            to > now && to <= now.next_monthly(1, 0) && to <= now.plus_days(7),
            "AdvanceOneWeekOrMonthBoundary"
        );
        sim.store.begin()?;
        let n = sim.store.event_counts()?.iter().map(|x| x.1).sum::<i64>();
        ensure!(
            n == stamp.expected_revision
                && sim.store.meta_get("now")?.as_deref() == Some(now.0.to_string().as_str())
                && self.read()?.stamp == *stamp,
            "Stale"
        );
        sim.run_until(to)?;
        Ok(())
    }
}
