use super::*;
use crate::{events::Event, pack::Pack, replay::SavedReplay, rng::fnv1a};
use anyhow::Context;
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

/// Owner's explicitly selected resident. Not a network authentication scheme.
pub struct Desk {
    path: PathBuf,
    db: Connection,
    id: String,
    actor: Id,
    pack: u64,
}
#[derive(Debug, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub replayed: bool,
    pub event_ref: Seq,
    pub revision: Seq,
    pub cost_minutes: u8,
    pub amount_minor: i64,
    pub recipient: Option<Id>,
    pub through: Option<SimTime>,
}
fn key(path: &Path) -> Result<String> {
    let p = path.canonicalize()?;
    let m = p.metadata()?;
    let born = m
        .created()?
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    #[cfg(unix)]
    let serial = {
        use std::os::unix::fs::MetadataExt;
        (m.dev(), m.ino())
    };
    #[cfg(not(unix))]
    let serial = (0u64, 0u64);
    Ok(format!(
        "save146-{:016x}",
        fnv1a(format!("{p:?}:{born}:{serial:?}").as_bytes())
    ))
}
fn read(db: &Connection, pack: u64) -> Result<(World, Seq)> {
    let draft: bool = db.query_row(
        "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
        [],
        |r| r.get(0),
    )?;
    ensure!(!draft, "unconfirmed studio");
    let mut w = World::default();
    let mut sr = SavedReplay::read(db)?;
    let mut rev = 0;
    let mut q = db.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = q.query([])?;
    while let Some(row) = rows.next()? {
        rev = row.get(0)?;
        let at = SimTime(row.get(1)?);
        let e: Event =
            serde_json::from_str(row.get_ref(4)?.as_str()?).context("invalid journal payload")?;
        ensure!(
            e.kind() == row.get_ref(2)?.as_str()? && e.subject() == row.get::<_, Option<u32>>(3)?,
            "event index differs from payload"
        );
        if let Event::WorldCreated { pack_hash, .. } = &e {
            ensure!(*pack_hash == pack, "pack changed")
        }
        sr.apply(&mut w, rev, at, &e)?;
    }
    sr.finish(&mut w)?;
    Ok((w, rev))
}
impl Desk {
    pub fn open(path: &Path, pack: &Pack, actor: Id, writes: bool) -> Result<Self> {
        ensure!(
            pack.world.currency == "UAH",
            "unsupported settlement currency"
        );
        let path = path.canonicalize()?;
        let id = key(&path)?;
        let flags = if writes {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        };
        let db = Connection::open_with_flags(&path, flags)?;
        db.busy_timeout(std::time::Duration::from_secs(3))?;
        ensure!(key(&path)? == id, "world replaced");
        Ok(Self {
            path,
            id,
            db,
            actor,
            pack: pack.hash,
        })
    }
    pub fn inspect(&mut self) -> Result<Value> {
        let tx = self.db.transaction()?;
        ensure!(key(&self.path)? == self.id, "world replaced");
        let (w, rev) = read(&tx, self.pack)?;
        ensure!(alive(&w, self.actor), "actor unavailable");
        let offers:Vec<_>=w.subscriptions.offers.iter().filter(|(_,o)|alive(&w,o.owner)).map(|(id,o)|json!({"offer":id,"service":o.service,"provider":o.owner,"single_minor":o.single_minor,"family_minor":o.family_minor,"trial_days":o.trial_days})).collect();
        let seats: Vec<_> = w
            .subscriptions
            .subs
            .iter()
            .filter(|(_, s)| s.buyer != self.actor)
            .filter_map(|(id, s)| {
                let invited = s.invited.contains(&self.actor)
                    && w.now < s.due
                    && family(&w, s.buyer, self.actor)
                    && alive(&w, w.subscriptions.offers[&s.offer].owner);
                let active = access(&w, *id, self.actor);
                (invited || active)
                    .then(|| json!({"subscription":id,"invited":invited,"access_now":active}))
            })
            .collect();
        let v = json!({"simulation":true,"world_id":self.id,"revision":rev,"minute":w.now.0,"actor":self.actor,"wallet_minor":w.residents[&self.actor].cash_minor,"offers":offers,"calendar":calendar(&w,self.actor),"shared":seats});
        tx.commit()?;
        Ok(v)
    }
    pub fn send(&mut self, r: Request) -> Result<Receipt> {
        ensure!(
            r.actor == self.actor && r.world_id == self.id,
            "wrong resident/world"
        );
        let tx = self
            .db
            .transaction_with_behavior(TransactionBehavior::Immediate)?;
        ensure!(key(&self.path)? == self.id, "world replaced");
        let (w, rev) = read(&tx, self.pack)?;
        ensure!(alive(&w, r.actor), "actor unavailable");
        let (existing, replayed) = if let Some(&seq) = w.subscriptions.processed.get(&r.request_id)
        {
            let p: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |row| {
                    row.get(0)
                })?;
            let Event::SubscriptionV1 { record } = serde_json::from_str(&p)? else {
                bail!("invalid past receipt")
            };
            ensure!(record.request == r, "conflicting retry");
            (*record, true)
        } else {
            let rec = prepare(&w, rev + 1, w.now, &r)?;
            let payload = serde_json::to_string(&Event::SubscriptionV1 {
                record: Box::new(rec.clone()),
            })?;
            ensure!(tx.execute("INSERT INTO events(t,kind,subject,payload) VALUES(?1,'subscription_v1',NULL,?2)",params![w.now.0,&payload])?==1 && tx.last_insert_rowid()==rev+1,"unexpected journal write");
            let exact:bool=tx.query_row("SELECT (SELECT max(seq) FROM events)=?1 AND EXISTS(SELECT 1 FROM events WHERE seq=?1 AND t=?2 AND kind='subscription_v1' AND subject IS NULL AND payload=?3)",params![rev+1,w.now.0,payload],|row|row.get(0))?;
            ensure!(exact, "receipt rewrite");
            let seal = w.subscriptions.advanced_seal(&rec).to_string();
            tx.execute("INSERT INTO meta(key,value) VALUES(?1,?2) ON CONFLICT(key) DO UPDATE SET value=excluded.value",params![SEAL,&seal])?;
            let stored: String =
                tx.query_row("SELECT value FROM meta WHERE key=?1", [SEAL], |row| {
                    row.get(0)
                })?;
            ensure!(stored == seal, "receipt seal not stored");
            (rec, false)
        };
        tx.commit()?;
        Ok(Receipt {
            accepted: true,
            replayed,
            event_ref: existing.seq,
            revision: rev.max(existing.seq),
            cost_minutes: 0,
            amount_minor: existing.amount_minor,
            recipient: existing.recipient,
            through: existing.through,
        })
    }
}
