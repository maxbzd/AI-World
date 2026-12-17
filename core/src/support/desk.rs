//! Local owner only: the host supplies authority, never the serialized intent.
//! A single read snapshot covers the journal and its watermark. Other writers
//! invalidate this handle even when they edit a row without advancing seq.
use super::*;
use crate::{pack::Pack, replay::SavedReplay, rng::fnv1a};
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Access {
    Disabled,
    Observer,
    Player(Person),
}

#[derive(Clone, Debug, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: String,
    pub event_refs: Vec<Seq>,
    pub revision: Seq,
    pub amount_minor: i64,
    pub cost_minutes: i64,
    pub posting: Option<Posting>,
}
pub type Outcome = Result<Receipt>;

pub struct Desk {
    pub(super) w: World,
    db: Connection,
    location: PathBuf,
    generation: i64,
    pub(super) world_id: String,
    pub(super) rev: Seq,
    pub(super) access: Access,
}

/// Binds commands to one physical local save. A copy, a new file at the
/// old location, or a move invalidates old pending requests. Never expose
/// the local filename. #93 must supply the canonical ID in a shared host.
fn key(path: &Path) -> Result<String> {
    let path = path.canonicalize()?;
    let meta = path.metadata()?;
    let created = meta
        .created()?
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    #[cfg(unix)]
    let serial = {
        use std::os::unix::fs::MetadataExt;
        format!("{}:{}", meta.dev(), meta.ino())
    };
    #[cfg(not(unix))]
    let serial = String::new();
    Ok(format!(
        "local129-{:016x}",
        fnv1a(format!("{:?}:{created}:{serial}", path).as_bytes())
    ))
}
fn version(db: &Connection) -> Result<i64> {
    Ok(db.query_row("PRAGMA data_version", [], |row| row.get(0))?)
}

impl Desk {
    pub fn open(path: &Path, pack: &Pack, access: Access) -> Result<Self> {
        ensure!(access != Access::Disabled, "support disabled");
        let world_id = key(path)?;
        let flags = if access == Access::Observer {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        } else {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        };
        let mut db = Connection::open_with_flags(path, flags)?;
        let generation = version(&db)?;
        let tx = db.transaction()?;
        let draft: bool = tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
            [],
            |r| r.get(0),
        )?;
        ensure!(!draft, "unconfirmed draft");
        let mut w = World::default();
        let mut check = SavedReplay::read(&tx)?;
        let mut rev = 0;
        {
            let mut q = tx.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
            let mut rows = q.query([])?;
            while let Some(row) = rows.next()? {
                rev = row.get(0)?;
                let ev: Event = serde_json::from_str(row.get_ref(4)?.as_str()?)?;
                if let Event::WorldCreated { pack_hash, .. } = &ev {
                    ensure!(*pack_hash == pack.hash, "pack changed");
                }
                ensure!(
                    ev.kind() == row.get_ref(2)?.as_str()?
                        && ev.subject() == row.get::<_, Option<u32>>(3)?,
                    "event identity changed"
                );
                check.apply(&mut w, rev, SimTime(row.get(1)?), &ev)?;
            }
        }
        check.finish(&mut w)?;
        tx.commit()?;
        let desk = Self {
            db,
            location: path.to_owned(),
            world_id,
            access,
            w,
            generation,
            rev,
        };
        desk.fresh()?;
        Ok(desk)
    }

    pub(super) fn fresh(&self) -> Result<()> {
        ensure!(
            key(&self.location)? == self.world_id && version(&self.db)? == self.generation,
            "stale desk; reopen"
        );
        Ok(())
    }
    pub fn revision(&self) -> i64 {
        self.rev
    }
    pub fn world_id(&self) -> &str {
        &self.world_id
    }
    pub fn minute(&self) -> i64 {
        self.w.now.0
    }

    pub fn send(&mut self, r: Request) -> Outcome {
        let rev = self.rev;
        let reject = |why: &str| {
            Ok(Receipt {
                accepted: false,
                reason: why.into(),
                event_refs: vec![],
                revision: rev,
                amount_minor: 0,
                cost_minutes: 0,
                posting: None,
            })
        };
        let receipt = |e: &Record, why: &str| Receipt {
            accepted: true,
            reason: why.into(),
            event_refs: vec![e.seq],
            revision: rev.max(e.seq),
            amount_minor: e.request.quote_minor,
            cost_minutes: 0,
            posting: e.posting.clone(),
        };
        if self.access != Access::Player(r.actor)
            || r.world_id != self.world_id
            || !active(&self.w, r.actor, self.w.now)
        {
            return reject("unavailable");
        }
        self.fresh()?;
        let tx = self
            .db
            .transaction_with_behavior(TransactionBehavior::Immediate)?;
        if version(&tx)? != self.generation || key(&self.location)? != self.world_id {
            return reject("stale");
        }
        if let Some(&seq) = self.w.support.processed.get(&r.request_id) {
            let body: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |row| {
                    row.get(0)
                })?;
            let Event::SupportV1 { record } = serde_json::from_str(&body)? else {
                bail!("invalid receipt")
            };
            if record.request != r {
                return reject("conflicting retry");
            }
            return Ok(receipt(&record, "replayed"));
        }
        let t = self.w.now;
        let record = match prepare(&self.w, t, rev + 1, &r) {
            Ok(x) => x,
            Err(e) => return reject(&e.to_string()),
        };
        let result = receipt(&record, "applied");
        let event = Event::SupportV1 {
            record: Box::new(record),
        };
        let payload = serde_json::to_string(&event)?;
        let changed = tx.execute(
            "INSERT INTO events (t,kind,subject,payload) VALUES (?1,?2,NULL,?3)",
            params![t.0, event.kind(), payload],
        )?;
        ensure!(
            changed == 1 && tx.last_insert_rowid() == rev + 1,
            "receipt not written"
        );
        let persisted:bool=tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM events WHERE seq=?1 AND t=?2 AND kind=?3 AND subject IS NULL AND payload=?4) AND (SELECT max(seq) FROM events)=?1",
            params![rev+1,t.0,event.kind(),payload],|row|row.get(0))?;
        ensure!(persisted, "receipt changed");
        tx.commit()?;
        self.w.apply(t, &event);
        self.rev += 1;
        Ok(result)
    }
}
