//! Atomic writes on the existing R6 log. No new tables. A marker count
//! prevents a stripped receipt silently turning into an ordinary action.
use super::*;
use crate::{sim::Sim, store::Store};
use anyhow::{Result, ensure};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior};

const COUNT: &str = "sources112.receipts";
pub(crate) fn count(db: &Connection) -> Result<u64> {
    let raw: Option<String> = db
        .query_row("SELECT value FROM meta WHERE key=?1", [COUNT], |r| r.get(0))
        .optional()?;
    Ok(raw.map(|s| s.parse()).transpose()?.unwrap_or(0))
}

impl Store {
    fn sources_head(&self, w: &World) -> Result<bool> {
        let (n,water,clock):(i64,i64,String)=self.sources_db().query_row(
            "SELECT MAX(seq),(SELECT seq FROM sqlite_sequence WHERE name='events'),(SELECT value FROM meta WHERE key='now') FROM events",[],
            |row|Ok((row.get(0)?,row.get(1)?,row.get(2)?)))?;
        ensure!(n == water, "Оборван журнал источников");
        Ok(n == w.sources.revision
            && clock.parse::<i64>()? == w.now.0
            && count(self.sources_db())? == w.sources.count())
    }
}

impl Receipt {
    fn result(&self) -> ResultInfo {
        let seq = self.command.expected_revision + 1;
        ResultInfo {
            accepted: true,
            reason: Reason::Committed,
            revision: seq,
            event_refs: vec![seq],
            cost_minutes: self.effect.cost_minutes,
            amount_minor: 0,
            followed: self.effect.followed,
        }
    }
}

impl Sim {
    /// Scope supplied by the active save, never copied from a client command.
    pub fn own_publication(
        &self,
        active_world: &str,
        actor: ResidentId,
        id: PostId,
    ) -> Check<Reference> {
        self.world
            .sources
            .address(&self.world, active_world, actor, id, self.world.now)
    }

    /// Observation never marks content as read or spends minutes.
    pub fn source_path(&self, access: &Access<'_>, target: &Reference) -> Check<Vec<Link>> {
        if !self
            .store
            .sources_head(&self.world)
            .map_err(|_| Reason::Unavailable)?
        {
            return Err(Reason::Stale);
        }
        self.world
            .sources
            .path(target, self.world.now, Some(access))
            .map(|p| p.into_iter().cloned().collect())
    }

    /// Only an authenticated reader may inspect their own evidence; do not
    /// hand this projection to a general-purpose public news feed.
    pub fn source_opinion(&self, reader: &Access<'_>, claim: &Reference) -> Check<Opinion> {
        if !self
            .store
            .sources_head(&self.world)
            .map_err(|_| Reason::Unavailable)?
        {
            return Err(Reason::Stale);
        }
        if !self
            .world
            .residents
            .get(&reader.actor)
            .is_some_and(|r| r.alive && !r.real)
        {
            return Err(Reason::Denied);
        }
        self.world
            .sources
            .opinion(reader.actor, claim, self.world.now, Some(reader))
    }

    /// Opt in by calling this method explicitly. Ordinary R6 runs never do.
    /// Retry the exact command after reopening on an ambiguous I/O failure.
    pub fn confirm_source(&mut self, host: &Admission<'_>, c: Command) -> Result<ResultInfo> {
        self.confirm_source_at(host, c, |_| Ok(()))
    }

    fn confirm_source_at(
        &mut self,
        host: &Admission<'_>,
        c: Command,
        hook: impl FnOnce(&Connection) -> Result<()>,
    ) -> Result<ResultInfo> {
        let w = &self.world;
        let reject = |reason| {
            Ok(ResultInfo {
                accepted: false,
                reason,
                revision: w.sources.revision,
                event_refs: Vec::new(),
                cost_minutes: 0,
                amount_minor: 0,
                followed: None,
            })
        };
        if host.viewer.active_world != c.world_id
            || host.viewer.actor != c.actor
            || c.target.world_id != c.world_id
        {
            return reject(Reason::WrongScope);
        }
        let tx =
            Transaction::new_unchecked(self.store.sources_db(), TransactionBehavior::Immediate)?;
        if !self.store.sources_head(w)? {
            return reject(Reason::Stale);
        }
        if let Some((seq, hash)) = w.sources.requests.get(&c.request_id) {
            let (t, kind, subject, payload): (i64, String, Option<u32>, String) = tx.query_row(
                "SELECT t,kind,subject,payload FROM events WHERE seq=?1",
                [seq],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
            )?;
            let ev: Event = serde_json::from_str(&payload)?;
            let Some(r) = receipt(&ev) else {
                anyhow::bail!("Нет записи источника №{seq}")
            };
            ensure!(
                r.command.expected_revision.checked_add(1) == Some(*seq)
                    && r.command.expected_minute == t
                    && subject == ev.subject()
                    && kind == ev.kind()
                    && fingerprint(&ev) == *hash,
                "Повреждение записи источника №{seq}"
            );
            if c != r.command {
                return reject(Reason::Conflict);
            }
            return Ok(r.result());
        }
        if !(host.approves)(&c) || self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return reject(Reason::Denied);
        }
        let effect = match w.sources.plan(w, &c, w.now, Some(&host.viewer)) {
            Ok(e) => e,
            Err(r) => return reject(r),
        };
        if effect.cost_minutes > host.free_minutes {
            return reject(Reason::Busy);
        }
        let id = c.actor;
        let followed = effect.followed;
        let record = Box::new(Receipt {
            payload_version: 1,
            command: c,
            effect,
        });
        let reply = record.result();
        let tag = (id, Delta::SourceReceipt { record });
        let ev = if let Some(target) = followed {
            let mut actions = self.judge_source_follow(id, target, LABEL)?;
            let [a] = actions.as_mut_slice() else {
                return reject(Reason::Unavailable);
            };
            if !a.ok {
                return reject(Reason::Unavailable);
            }
            a.effects.push(tag);
            Event::ActionResolved {
                id,
                intent: LABEL.into(),
                actions,
            }
        } else {
            Event::Effects {
                id,
                cause: LABEL.into(),
                effects: vec![tag],
            }
        };
        check(w, reply.revision, w.now, &ev)?;
        let seq = self.store.append(w.now, &ev)?;
        ensure!(seq == reply.revision, "Сменилась ревизия");
        self.store
            .meta_set(COUNT, &(w.sources.count() + 1).to_string())?;
        hook(&tx)?;
        tx.commit()?;
        self.world.apply(self.world.now, &ev);
        Ok(reply)
    }
}

#[cfg(test)]
mod tests;
