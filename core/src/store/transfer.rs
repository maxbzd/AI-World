//! An optional index on the existing game event, not a second monetary journal.
//! Nothing is installed on a legacy save until explicitly prepared by its operator.
use super::*;
use anyhow::{Context, ensure};

impl Store {
    pub(crate) fn lock_transfer(&self) -> Result<()> {
        ensure!(
            !self.in_tx.get(),
            "transfer requires its own save transaction"
        );
        // NORMAL is adequate for regular sim steps. A delivered payment receipt
        // merits SQLite's stronger sync guarantee (subject to the filesystem).
        self.conn
            .execute_batch("PRAGMA synchronous=FULL; BEGIN IMMEDIATE")?;
        self.in_tx.set(true);
        Ok(())
    }

    pub(crate) fn transfer_scope(&self, file: &Path, prepare: bool) -> Result<String> {
        let nonce = match self.meta_get("ordinary_transfer_nonce_v1")? {
            Some(value) => value,
            None if prepare => {
                self.conn.execute_batch(
                    "ALTER TABLE events ADD COLUMN ordinary_intent TEXT;
                    CREATE UNIQUE INDEX ordinary_intent_v1 ON events(ordinary_intent)
                    WHERE ordinary_intent IS NOT NULL;",
                )?;
                let nonce: String =
                    self.conn
                        .query_row("SELECT lower(hex(randomblob(16)))", [], |r| r.get(0))?;
                self.meta_set("ordinary_transfer_nonce_v1", &nonce)?;
                nonce
            }
            None => bail!("this save has not been prepared for transfers"),
        };
        ensure!(
            nonce.len() == 32 && nonce.bytes().all(|b| b.is_ascii_hexdigit()),
            "invalid transfer scope"
        );
        // Distinguish forks/file copies with identical history, not just seeds. Paths stay local.
        let path = file.canonicalize()?;
        Ok(format!(
            "{nonce}.{:016x}",
            crate::rng::fnv1a(path.as_os_str().as_encoded_bytes())
        ))
    }

    pub(crate) fn tag_transfer(&self, key: &str) -> Result<()> {
        ensure!(self.in_tx.get(), "no transfer transaction");
        let n = self.conn.execute(
            "UPDATE events SET ordinary_intent=? WHERE seq=last_insert_rowid()
                                   AND kind='action_resolved' AND ordinary_intent IS NULL",
            [key],
        )?;
        ensure!(n == 1, "missing transfer event");
        Ok(())
    }

    pub(crate) fn transfer_event(&self, key: &str) -> Result<Option<(i64, Event)>> {
        let row = self
            .conn
            .query_row(
                "SELECT seq,payload FROM events WHERE ordinary_intent=?",
                [key],
                |r| Ok((r.get(0)?, r.get::<_, String>(1)?)),
            )
            .optional()?;
        row.map(|(seq, json)| {
            Ok((
                seq,
                serde_json::from_str(&json).context("invalid transfer event")?,
            ))
        })
        .transpose()
    }
}
