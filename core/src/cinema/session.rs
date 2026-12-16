use super::*;
use crate::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    store::Store,
};
use anyhow::{Context, bail};
use rusqlite::{Connection, Transaction, TransactionBehavior};
use std::path::{Path, PathBuf};

/// Selected by the *host*, never by a request. The CLI is for the owner of a
/// stopped local copy. This is not a remotely callable identity provider.
#[derive(Debug, Clone, Copy)]
pub enum Access {
    Disabled,
    Observer,
    God(u32),
}

pub struct Session {
    path: PathBuf,
    id: String,
    access: Access,
    revision: i64,
    data_version: i64,
    sim: Sim,
}

#[derive(Serialize, Debug)]
pub struct Outcome {
    pub accepted: bool,
    pub replayed: bool,
    pub revision: i64,
    pub receipt: Receipt,
}

// Versions are comparable only on the same connection. SQLite does not
// increment this cursor for commits made through that connection itself.
// Guard against a concurrent in-place rewrite with the same seq and clock.
fn version(c: &Connection) -> Result<i64> {
    Ok(c.query_row("PRAGMA data_version", [], |r| r.get(0))?)
}

fn clock(c: &Connection) -> Result<(Id, SimTime)> {
    let (high, last, t, pending): (i64, i64, String, bool) = c.query_row(
        "SELECT seq, (SELECT max(seq) FROM events), value,
        EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')
        FROM sqlite_sequence, meta WHERE name='events' AND key='now'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
    )?;
    ensure!(
        !pending && high == last && (1..=MAX_SEQ).contains(&last),
        "invalid or unfinished save"
    );
    Ok((last, SimTime(t.parse()?)))
}

// A branch/copy or a replacement at the same path must not accept a request
// prepared for the previous open file. No filesystem details go into the DTO.
fn file_id(path: &Path) -> Result<String> {
    let m = path.metadata()?;
    let mut key = path.as_os_str().as_encoded_bytes().to_vec();
    key.extend(
        m.created()?
            .duration_since(std::time::UNIX_EPOCH)?
            .as_nanos()
            .to_le_bytes(),
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        key.extend(m.dev().to_le_bytes());
        key.extend(m.ino().to_le_bytes());
    }
    Ok(format!("cinema-{:016x}", fnv1a(&key)))
}

impl Session {
    /// Load and validate one full save before exposing any projection.
    pub fn open(path: &Path, pack: Pack, access: Access) -> Result<Self> {
        ensure!(!matches!(access, Access::Disabled), "cinema disabled");
        let path = path.canonicalize()?;
        let id = file_id(&path)?;
        let guard = Store::open(&path)?;
        let before = version(guard.cinema_connection()?)?;
        let (revision, minute) = clock(guard.cinema_connection()?)?;
        let sim = Sim::open_saved(
            &path,
            pack,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        ensure!(minute == sim.world.now, "changed clock");
        let session = Self {
            path,
            id,
            access,
            revision,
            data_version: version(sim.store.cinema_connection()?)?,
            sim,
        };
        ensure!(
            before == version(guard.cinema_connection()?)?,
            "changed save"
        );
        session.current()?;
        Ok(session)
    }

    pub fn id(&self) -> &str {
        &self.id
    }
    pub fn revision(&self) -> Id {
        self.revision
    }
    pub fn now(&self) -> SimTime {
        self.sim.world.now
    }
    pub(super) fn world(&self) -> &World {
        &self.sim.world
    }

    fn current(&self) -> Result<()> {
        ensure!(
            file_id(&self.path)? == self.id
                && clock(self.sim.store.cinema_connection()?)? == (self.revision, self.now())
                && version(self.sim.store.cinema_connection()?)? == self.data_version,
            "stale world"
        );
        Ok(())
    }
    pub fn catalog(&self) -> Result<Catalog> {
        let result = Catalog::build(self, None);
        self.current()?;
        Ok(result)
    }
    pub fn desk(&self) -> Result<Desk> {
        let Access::God(who) = self.access else {
            bail!("God mode required")
        };
        let result = Desk::build(self, who)?;
        self.current()?;
        Ok(result)
    }

    pub fn submit(&mut self, q: Request) -> Result<Outcome> {
        let Access::God(who) = self.access else {
            bail!("God mode required")
        };
        ensure!(
            who == q.actor && self.id == q.world_id,
            "wrong actor or world"
        );
        let tx = Transaction::new_unchecked(
            self.sim.store.cinema_connection()?,
            TransactionBehavior::Immediate,
        )?;
        self.current()?;
        let w = &self.sim.world;
        let now = w.now;
        command::person(w, who, now)?;
        if let Some(seq) = w.cinema.requests.get(&q.request_id) {
            let body: String = tx.query_row(
                "SELECT payload FROM events WHERE seq=?1 AND kind='cinema_v1'",
                [seq],
                |r| r.get(0),
            )?;
            let Event::CinemaV1 { record } = serde_json::from_str(&body)? else {
                bail!("invalid receipt")
            };
            ensure!(record.request == q, "request conflict");
            tx.commit()?;
            return Ok(Outcome {
                accepted: true,
                replayed: true,
                revision: self.revision,
                receipt: record.receipt,
            });
        }
        let seq = self.revision + 1;
        let receipt = command::plan(w, &q, seq, now).context("cinema refused")?;
        let event = Event::CinemaV1 {
            record: Box::new(Record {
                payload_version: 1,
                request: q,
                receipt: receipt.clone(),
            }),
        };
        ensure!(
            self.sim.store.append(now, &event)? == seq,
            "stale event sequence"
        );
        tx.commit()?;
        self.sim.world.apply(now, &event);
        self.revision = seq;
        Ok(Outcome {
            accepted: true,
            replayed: false,
            revision: seq,
            receipt,
        })
    }
}
