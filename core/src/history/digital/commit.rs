//! IMMEDIATE keeps the clock, head check and insert in one SQLite snapshot.
//! Dropping the transaction rolls it back. Never touch World before COMMIT.
use super::*;
use rusqlite::Connection;

fn read(db: &Connection, seq: i64) -> Result<(i64, Event)> {
    let (minute, kind, subject, json): (i64, String, Option<u32>, String) = db.query_row(
        "SELECT t,kind,subject,payload FROM events WHERE seq=?1",
        [seq],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
    )?;
    let ev: Event = serde_json::from_str(&json)?;
    ensure!(
        kind == ev.kind() && subject == ev.subject(),
        "Нарушен индекс записи №{seq}"
    );
    Ok((minute, ev))
}

// One integrity watermark in the existing meta table, not an index or
// another event stream. A stripped marker must not become a plain R6 payment.
const COUNT: &str = "history93.receipts";
pub(crate) fn receipt_count(db: &Connection) -> Result<u64> {
    use rusqlite::OptionalExtension;
    let n: Option<String> = db
        .query_row("SELECT value FROM meta WHERE key=?1", [COUNT], |r| r.get(0))
        .optional()?;
    Ok(n.map(|v| v.parse()).transpose()?.unwrap_or(0))
}

fn head(db: &Connection) -> Result<(i64, i64, u64)> {
    let (seq, last, now): (i64, i64, String) = db.query_row(
        "SELECT seq,(SELECT MAX(seq) FROM events),(SELECT value FROM meta WHERE key='now')
         FROM sqlite_sequence WHERE name='events'",
        [],
        |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
    )?;
    ensure!(seq == last, "Журнал оборван");
    Ok((seq, now.parse::<i64>()?, receipt_count(db)?))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Boundary {
    BeforeCommit,
    AfterCommit,
}

impl Sim {
    /// Explicit opt-in for a host-authorized operation on the active save.
    /// Expected refusals are replies. Broken data or SQLite failures are
    /// errors: reopen the save before retrying the *unchanged* command.
    pub fn confirm_digital(&mut self, host: &Admission<'_>, cmd: Command) -> Result<Reply> {
        self.confirm_at(host, cmd, |_| {})
    }

    /// Bounded historical evidence, without a text field. Internal use only;
    /// a viewer must enforce present-day visibility when resolving a link.
    pub fn digital_evidence(
        &self,
        world: &str,
        actor: u32,
        request_id: &str,
    ) -> Result<Option<Evidence>> {
        let Some(seq) = self
            .world
            .digital
            .0
            .get(world)
            .and_then(|s| s.requests.get(request_id))
        else {
            return Ok(None);
        };
        let (minute, event) = read(self.store.history_connection(), *seq)?;
        let r = record(&event).context("Нет цифровой квитанции")?;
        ensure!(
            r.command.request_id == request_id
                && r.command.world_id == world
                && r.command.expected_revision.checked_add(1) == Some(*seq)
                && r.command.expected_minute == minute,
            "Изменена цифровая квитанция"
        );
        Ok((r.command.actor == actor).then(|| r.evidence(*seq, minute)))
    }

    pub(super) fn confirm_at(
        &mut self,
        host: &Admission<'_>,
        c: Command,
        hook: impl Fn(Boundary),
    ) -> Result<Reply> {
        let w = &self.world;
        let reject = |reason| {
            Ok(Reply {
                accepted: false,
                reason,
                event_refs: vec![],
                revision: w.journal_revision,
                cost_minutes: 0,
                amount_minor: 0,
                post_id: None,
            })
        };
        if host.active_world != c.world_id
            || host.actor != c.actor
            || host.app_id != c.target.id
            || c.target.world_id != c.world_id
        {
            return reject(Reason::WrongScope);
        }
        let t = w.now;
        let db = self.store.history_connection();
        let tx =
            rusqlite::Transaction::new_unchecked(db, rusqlite::TransactionBehavior::Immediate)?;
        let (last, now, count) = head(&tx)?;
        if now != t.0 {
            return reject(Reason::Stale);
        }
        if last != w.journal_revision {
            // Another handle won the identical command. Only a single
            // matching, validated row can advance this handle without reopen.
            if w.journal_revision.checked_add(1) == Some(last) && count == w.digital.count() + 1 {
                let (minute, event) = read(&tx, last)?;
                if let Some(r) = record(&event).filter(|r| r.command == c && minute == t.0) {
                    check(w, last, t, &event)?;
                    let result = r.evidence(last, minute).result;
                    tx.commit()?;
                    self.world.apply(t, &event);
                    return Ok(result);
                }
            }
            return reject(Reason::Stale);
        }
        ensure!(count == w.digital.count(), "Нет части цифровых квитанций");
        // A confirmed operation is history, even after revocation or upgrades.
        // Neither re-run the judge nor reveal the original content on retry.
        if let Some(seq) = w.digital.find(&c) {
            let (minute, event) = read(&tx, seq)?;
            let r = record(&event).context("Нет подтверждения команды")?;
            if r.command != c {
                return reject(Reason::Conflict);
            }
            ensure!(
                c.expected_minute == minute && c.expected_revision.checked_add(1) == Some(seq),
                "Неверные реквизиты подтверждённой команды"
            );
            return Ok(r.evidence(seq, minute).result);
        }
        if c.expected_revision != w.journal_revision
            || c.expected_minute != t.0
            || c.target.version != host.version
        {
            return reject(Reason::Stale);
        }
        if !host.allowed {
            return reject(Reason::PermissionDenied);
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") {
            return reject(Reason::Unavailable);
        }
        let sources = match c.validate(w, t) {
            Ok(v) => v,
            Err(reason) => return reject(reason),
        };
        let actor = c.actor;
        let mut native = None;
        let mut cost = if matches!(
            c.payload,
            Payload::Action {
                action: Action::Open
            }
        ) {
            1
        } else {
            0
        };
        let mut post_id = None;
        if let Some(p) = c.primitive() {
            let mut actions = self.judge_now(actor, LABEL, &[p], t)?;
            if actions.len() != 1 || !actions[0].ok {
                return reject(Reason::Refused);
            }
            let action = actions.remove(0);
            cost = action.minutes;
            post_id = action.effects.iter().find_map(|(_, d)| match d {
                Delta::Post { id, .. } => Some(*id),
                _ => None,
            });
            native = Some(action);
        }
        if cost > host.free_minutes || !c.interval(w, t, cost) {
            return reject(Reason::Busy);
        }
        let r = Record {
            payload_version: VERSION,
            command: c,
            source_refs: sources,
            cost_minutes: cost,
            post_id,
        };
        let seq = w
            .journal_revision
            .checked_add(1)
            .context("Слишком длинный журнал")?;
        let reply = r.evidence(seq, t.0).result;
        let delta = (
            actor,
            Delta::Digital {
                record: Box::new(r),
            },
        );
        let event = if let Some(mut action) = native {
            action.effects.push(delta);
            Event::ActionResolved {
                id: actor,
                intent: LABEL.into(),
                actions: vec![action],
            }
        } else {
            Event::Effects {
                id: actor,
                cause: LABEL.into(),
                effects: vec![delta],
            }
        };
        check(w, seq, t, &event)?;
        ensure!(
            self.store.append(t, &event)? == seq,
            "Сместилась граница журнала"
        );
        self.store.meta_set(COUNT, &(count + 1).to_string())?;
        hook(Boundary::BeforeCommit);
        tx.commit()?;
        hook(Boundary::AfterCommit);
        // Neither of the two native primitives creates a scheduler task.
        self.world.apply(t, &event);
        self.stats.events += 1;
        Ok(reply)
    }
}
