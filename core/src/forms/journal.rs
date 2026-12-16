use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// Selected by the host, not deserialized from the proposed command.
#[derive(Clone, Copy)]
pub enum Access<'a> {
    Off,
    Session {
        world_id: &'a str,
        actor: Option<u32>,
    },
    /// The editor is disabled in this host. Linked forms do not grant access
    /// to an otherwise unavailable source; native one-page forms still work.
    Standalone {
        world_id: &'a str,
        actor: Option<u32>,
    },
}

impl<'a> Access<'a> {
    pub(super) fn scope(self) -> Option<(&'a str, Option<u32>, bool)> {
        match self {
            Self::Off => None,
            Self::Session { world_id, actor } => Some((world_id, actor, true)),
            Self::Standalone { world_id, actor } => Some((world_id, actor, false)),
        }
    }
}

#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Conflict,
    Disabled,
    Unavailable,
    Invalid,
    Stale,
    Busy,
    Price,
    Funds,
    Duplicate,
    Expired,
    Limit,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: u16,
    pub amount_minor: i64,
    pub quoted_minor: Option<i64>,
    pub reserved_minutes: u16,
}

impl Outcome {
    fn new(reason: Reason, revision: i64, c: &Command, scope: Option<&Scope>) -> Self {
        let accepted = matches!(reason, Reason::Applied | Reason::Replayed);
        let mut out = Self {
            accepted,
            reason,
            revision,
            event_refs: vec![],
            cost_minutes: 0,
            amount_minor: 0,
            quoted_minor: None,
            reserved_minutes: 0,
        };
        if accepted {
            let seq = c.expected_revision + 1;
            out.event_refs.push(seq);
            if let Intent::Submit { total_minor, .. } = c.intent {
                out.quoted_minor = Some(total_minor);
                if let Some((a, b)) = scope
                    .and_then(|s| s.entries.get(&seq))
                    .and_then(|e| e.terms.slot())
                {
                    out.reserved_minutes = (b - a) as u16;
                }
            }
        }
        out
    }
}

// Compare both the committed watermark and the clock under the same lock.
pub(super) fn snapshot(conn: &Connection) -> Result<(i64, i64)> {
    let (seq, tail, clock, studio): (i64, i64, String, Option<String>) = conn.query_row(
        "SELECT seq, (SELECT MAX(seq) FROM events), (SELECT value FROM meta WHERE key='now'),
         (SELECT value FROM meta WHERE key='studio') FROM sqlite_sequence WHERE name='events'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
    )?;
    ensure!(
        seq == tail && studio.as_deref() != Some("pending"),
        "incomplete or draft world"
    );
    Ok((seq, clock.parse()?))
}

impl Sim {
    /// Err is *not* an acknowledgement. Reopen the save, retry the identical
    /// command (including the old clock), then use forms_view for live status.
    pub fn forms_command(&mut self, access: Access<'_>, c: Command) -> Result<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let deny = |why| Ok(Outcome::new(why, rev, &c, None));
        let Some((world_id, actor, linked)) = access.scope() else {
            return deny(Reason::Disabled);
        };
        if world_id != c.world_id || actor != Some(c.actor) || !available(w, c.actor, w.now) {
            return deny(Reason::Unavailable);
        }
        let tx = Transaction::new_unchecked(
            self.store.forms_connection()?,
            TransactionBehavior::Immediate,
        )?;
        let head = snapshot(&tx)?;
        if head != (rev, w.now.0) {
            return Ok(Outcome::new(Reason::Stale, head.0, &c, None));
        }
        if !linked
            && (matches!(&c.intent, Intent::Attach { .. })
                || matches!(&c.intent, Intent::Publish { terms, .. } if terms.source.is_some())
                || w.forms
                    .0
                    .get(world_id)
                    .is_some_and(|s| s.uses_source(&c.intent)))
        {
            return deny(Reason::Unavailable);
        }
        if let Some(scope) = w.forms.0.get(world_id)
            && let Some(seq) = scope.receipt(&c)
        {
            let raw: String = tx.query_row(
                "SELECT payload FROM events WHERE seq=?1 AND kind='site_form' AND subject IS NULL",
                [seq],
                |r| r.get(0),
            )?;
            let Event::SiteForm { record } = serde_json::from_str(&raw)? else {
                anyhow::bail!("wrong form receipt")
            };
            ensure!(
                record.payload_version == 1
                    && record.command.expected_revision.checked_add(1) == Some(seq),
                "invalid form receipt"
            );
            if record.command != c {
                return deny(Reason::Conflict);
            }
            return Ok(Outcome::new(Reason::Replayed, rev, &c, Some(scope)));
        }
        let record = Box::new(Record {
            payload_version: 1,
            command: c,
        });
        let at = w.now;
        if let Err(reason) = record.validate(w, at) {
            return Ok(Outcome::new(reason, rev, &record.command, None));
        }
        let event = Event::SiteForm { record };
        ensure!(
            self.store.append(at, &event)? == rev + 1,
            "unexpected form revision"
        );
        tx.commit()?;
        self.world.apply(at, &event);
        self.stats.events += 1;
        let Event::SiteForm { record } = &event else {
            unreachable!()
        };
        Ok(Outcome::new(
            Reason::Applied,
            rev + 1,
            &record.command,
            self.world.forms.0.get(world_id),
        ))
    }
}
