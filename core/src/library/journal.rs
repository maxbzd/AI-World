use super::*;
use crate::{events::Event, sim::Sim};
use anyhow::{Result as EngineResult, ensure};
use rusqlite::{Connection, Transaction, TransactionBehavior};

/// The host, not the serialized intent or an article link, selects the
/// perspective. In Desktop this is the local player's explicit God mode.
#[derive(Clone, Copy, Debug)]
pub enum Access<'a> {
    Disabled,
    Observer(&'a str),
    Player { world_id: &'a str, actor: u32 },
}

#[derive(Clone, Copy, Debug, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Reason {
    Applied,
    Replayed,
    Disabled,
    Invalid,
    Unavailable,
    Stale,
    Full,
    Conflict,
}

#[derive(Clone, Debug, Serialize)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: Reason,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub result: Option<Target>,
}

impl Outcome {
    fn rejected(reason: Reason, revision: i64) -> Self {
        Self {
            accepted: false,
            reason,
            event_refs: vec![],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
            result: None,
        }
    }
    fn receipt(r: &Request, seq: i64, reason: Reason, revision: i64) -> Self {
        let result = if let Action::Save { previous, .. } = &r.action {
            Some(
                Key {
                    id: previous.as_ref().map_or(seq, |t| t.id),
                    version: previous.as_ref().map_or(1, |t| t.version + 1),
                }
                .target(&r.world_id),
            )
        } else {
            None
        };
        Self {
            accepted: true,
            reason,
            event_refs: vec![seq],
            revision,
            cost_minutes: 0,
            amount_minor: 0,
            result,
        }
    }
}

fn current(c: &Connection, w: &World) -> EngineResult<bool> {
    let (rev,high,now,pending):(i64,i64,String,bool)=c.query_row(
        "SELECT (SELECT MAX(seq) FROM events), seq, value, EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')
         FROM sqlite_sequence,meta WHERE name='events' AND key='now'",[],
        |row|Ok((row.get(0)?,row.get(1)?,row.get(2)?,row.get(3)?)))?;
    Ok(!pending && rev == high && rev == w.journal_revision && now.parse::<i64>()? == w.now.0)
}

impl Sim {
    pub fn library_command(
        &mut self,
        access: Access<'_>,
        request: Request,
    ) -> EngineResult<Outcome> {
        let w = &self.world;
        let rev = w.journal_revision;
        let no = |why| Ok(Outcome::rejected(why, rev));
        let Access::Player { world_id, actor } = access else {
            return no(if matches!(access, Access::Disabled) {
                Reason::Disabled
            } else {
                Reason::Unavailable
            });
        };
        if request.actor != actor || request.world_id != world_id || !active(w, actor, w.now) {
            return no(Reason::Unavailable);
        }
        let tx = Transaction::new_unchecked(
            self.store.library_connection()?,
            TransactionBehavior::Immediate,
        )?;
        if !current(&tx, w)? {
            return no(Reason::Stale);
        }
        if let Some(seq) = w.library.repeated(&request) {
            let body: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |row| {
                    row.get(0)
                })?;
            let Event::Library { record } = serde_json::from_str(&body)? else {
                anyhow::bail!("library: invalid receipt")
            };
            if record.request != request {
                return no(Reason::Conflict);
            }
            return Ok(Outcome::receipt(&request, seq, Reason::Replayed, rev));
        }
        let file = match request.plan(w, w.now) {
            Err(reason) => return no(reason),
            Ok(Change::Saved { file, .. }) => file,
            Ok(_) => None,
        };
        let response = Outcome::receipt(&request, rev + 1, Reason::Applied, rev + 1);
        let event = Event::Library {
            record: Box::new(Record {
                payload_version: 1,
                request,
                file,
            }),
        };
        let now = w.now;
        ensure!(
            self.store.append(now, &event)? == rev + 1,
            "library: changed journal"
        );
        tx.commit()?;
        self.world.apply(now, &event);
        self.stats.events += 1;
        Ok(response)
    }

    pub fn read_library<T>(
        &self,
        access: Access<'_>,
        f: impl FnOnce(&Shelf<'_>) -> T,
    ) -> EngineResult<T> {
        let (world_id, actor) = match access {
            Access::Disabled => anyhow::bail!("library disabled"),
            Access::Player { world_id, actor } => {
                ensure!(active(&self.world, actor, self.world.now), "unavailable");
                (world_id, Some(actor))
            }
            Access::Observer(id) => (id, None),
        };
        ensure!(
            valid_token(world_id) && current(self.store.library_connection()?, &self.world)?,
            "unavailable"
        );
        let projection = f(&Shelf {
            world_id,
            actor,
            w: &self.world,
        });
        // An independent handle may have revoked this version during a
        // slow projection. Do not return a result from an obsolete grant.
        ensure!(
            current(self.store.library_connection()?, &self.world)?,
            "stale library"
        );
        Ok(projection)
    }
}
