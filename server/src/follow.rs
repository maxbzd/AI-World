//! Read-only, bounded public receipts for the People screen. No event payload
//! is a response type. The caller never sends a list name, diary or biography.
use super::{ApiError, AppState, Json, State, StatusCode, adapter::format_time};
use aiworld_core::{
    events::Event,
    initiatives::{Record, Stage},
    model::{Delta, GodOp, Marital, Primitive},
    projects::Status,
    time::SimTime,
    world::World,
};
use rusqlite::{Connection, OpenFlags};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeSet;

const WINDOW: i64 = 24_000;
const MAX_FACTS: usize = 2_048;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Selection {
    world_id: String,
    now_minutes: i64,
    digest: String,
    ids: Vec<u32>,
}

// Even when the event also carries a letter, exact pay, diagnosis, cause,
// intention, title of a private draft etc., only these fields can get out.
#[derive(Debug, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
enum Fact {
    Job { role: Option<String> },
    Hired { company: u32 },
    Quit,
    Move { city: String },
    District { district: String },
    Home,
    Dating,
    Married,
    Separated,
    Draft { project: u32 },
    Published { project: u32, title: String },
    Released { work: u32, title: String },
    Died,
    Revived,
}

#[derive(Serialize)]
struct Receipt {
    seq: i64,
    t: i64,
    date: String,
    source: &'static str,
    people: Vec<u32>,
    fact: Fact,
}

struct Edition<'a> {
    ids: &'a BTreeSet<u32>,
    rows: Vec<Receipt>,
    finished: BTreeSet<u32>,
}

impl Edition<'_> {
    fn take(&mut self, world: &World, seq: i64, t: i64, ev: &Event, gap_after: bool) {
        let ids = self.ids;
        let rows = &mut self.rows;
        let mut add = |people: &[u32], fact: Fact| {
            if rows.len() <= MAX_FACTS
                && people.iter().any(|i| ids.contains(i))
                && people.iter().all(|i| world.residents.contains_key(i))
                && (people.len() == 1 || people[0] != people[1])
            {
                rows.push(Receipt {
                    seq,
                    t,
                    date: format_time(t),
                    source: ev.kind(),
                    people: people.to_vec(),
                    fact,
                });
            }
        };
        let mut effect = |id: u32, d: &Delta| match d {
            Delta::SetJob { profession, .. } => add(
                &[id],
                Fact::Job {
                    role: profession.clone(),
                },
            ),
            Delta::Employ { business, .. } => add(&[id], Fact::Hired { company: *business }),
            Delta::Quit => add(&[id], Fact::Quit),
            Delta::MoveCity { city, .. } => add(&[id], Fact::Move { city: city.clone() }),
            Delta::MoveTo { district } => add(
                &[id],
                Fact::District {
                    district: district.clone(),
                },
            ),
            Delta::MoveIntoProperty { .. } => add(&[id], Fact::Home),
            Delta::Couple {
                with,
                status: Marital::Dating,
            } => add(&[id, *with], Fact::Dating),
            Delta::Couple {
                with,
                status: Marital::Married,
            } => add(&[id, *with], Fact::Married),
            Delta::Uncouple { with } => add(&[id, *with], Fact::Separated),
            Delta::Initiative { record } => {
                if let Record::Save { card, .. } = record.as_ref()
                    && card.stage == Stage::Published
                    && card.updated == SimTime(t)
                    && card.created <= card.updated
                    && card.owner == id
                    && world.initiatives.items.get(&card.id).is_some_and(|v| {
                        v.card.stage == Stage::Published && v.card.updated == card.updated
                    })
                {
                    let mut team = vec![id];
                    team.extend(card.partner);
                    add(
                        &team,
                        Fact::Published {
                            project: card.id,
                            title: card.title.clone(),
                        },
                    );
                }
            }
            _ => {}
        };
        match ev {
            Event::ActionResolved { id, actions, .. } => {
                for action in actions.iter().filter(|a| a.ok) {
                    for (who, d) in &action.effects {
                        effect(*who, d);
                    }
                }
                // Newest sequence first. A contribution alone is NOT completion.
                // Verify the last accepted contribution against the terminal
                // status and public "finished draft" flags, never expose entries.
                for action in actions.iter().rev().filter(|a| a.ok) {
                    if let Primitive::Contribute { project, .. } = &action.primitive
                        && !gap_after
                        && self.finished.insert(*project)
                        && let Some(p) = world.projects.for_member(*id).find(|p| p.id == *project)
                        && p.status == Status::Finished
                        && p.effort == [120, 120]
                        && p.updated == SimTime(t).date_string()
                        && p.entries.last().is_some_and(|last| last.author == *id)
                    {
                        add(&p.team, Fact::Draft { project: *project });
                    }
                }
            }
            Event::Effects { effects, .. } => {
                for (who, d) in effects {
                    effect(*who, d);
                }
            }
            Event::God { targets, ops, .. } => {
                for &id in targets.iter().filter(|&&i| ids.contains(&i)) {
                    for op in ops {
                        match op {
                            GodOp::SetJob { profession, .. } => add(
                                &[id],
                                Fact::Job {
                                    role: profession.clone(),
                                },
                            ),
                            GodOp::MoveCity { city, .. } => {
                                add(&[id], Fact::Move { city: city.clone() })
                            }
                            GodOp::Kill => add(&[id], Fact::Died),
                            GodOp::Revive => add(&[id], Fact::Revived),
                            _ => {}
                        }
                    }
                }
            }
            Event::StatusLost { id, city, .. } => add(&[*id], Fact::Move { city: city.clone() }),
            Event::WorkMonthly {
                id,
                work,
                finished_quality: Some(_),
                ..
            } => {
                if let Some(piece) = world.residents.get(id).and_then(|r| {
                    r.works
                        .iter()
                        .find(|x| x.id == *work && x.published == Some(SimTime(t)))
                }) {
                    add(
                        &[*id],
                        Fact::Released {
                            work: *work,
                            title: piece.title.clone(),
                        },
                    );
                }
            }
            Event::Died { id, .. } => add(&[*id], Fact::Died),
            _ => {}
        }
    }
}

fn edition(
    conn: &Connection,
    w: &World,
    q: &Selection,
    ids: &BTreeSet<u32>,
) -> anyhow::Result<Value> {
    // One read transaction. Inspect continuity across *all* sequence numbers,
    // materialize only the six relevant event kinds. Never infer order from t:
    // an agent's second action can be dated after another agent's later turn.
    let tx = conn.unchecked_transaction()?;
    let head: i64 = tx.query_row("SELECT COALESCE(MAX(seq),0) FROM events", [], |r| r.get(0))?;
    let mut floor = (head - WINDOW).max(0);
    let mut stmt = tx.prepare(
        "SELECT seq, t, kind, CASE WHEN kind IN
          ('action_resolved','effects','god','status_lost','work_monthly','died') THEN payload END
         FROM events WHERE seq > ? ORDER BY seq DESC",
    )?;
    let mut log = stmt.query([floor])?;
    let mut out = Edition {
        ids,
        rows: vec![],
        finished: BTreeSet::new(),
    };
    let mut scanned: i64 = 0;
    let mut pending = 0;
    while let Some(row) = log.next()? {
        let seq: i64 = row.get(0)?;
        let t: i64 = row.get(1)?;
        if t > w.now.0 {
            // Withhold future records; the viewer tracks both seq and time.
            pending += 1;
            if row.get::<_, String>(2)? == "action_resolved"
                && let Event::ActionResolved { actions, .. } =
                    serde_json::from_str(&row.get::<_, String>(3)?)?
            {
                for a in actions {
                    if a.ok
                        && let Primitive::Contribute { project, .. } = a.primitive
                    {
                        out.finished.insert(project);
                    }
                }
            }
        } else if let Some(payload) = row.get::<_, Option<String>>(3)? {
            let event: Event = serde_json::from_str(&payload)?;
            anyhow::ensure!(event.kind() == row.get::<_, String>(2)? && t >= 0);
            let before = out.rows.len();
            // A missing *later* sequence could be the actual last contribution.
            // Only the draft needs this inference; direct receipts stand alone.
            out.take(w, seq, t, &event, head - seq != scanned);
            if out.rows.len() > MAX_FACTS {
                // Cut only BETWEEN log entries. No partial team or operation.
                anyhow::ensure!(before > 0);
                out.rows.truncate(before);
                floor = seq;
                break;
            }
        }
        scanned += 1;
    }
    out.rows.sort_by_key(|r| std::cmp::Reverse((r.t, r.seq)));
    Ok(json!({
        "world_id":q.world_id, "now_minutes":w.now.0, "digest":q.digest,
        "ids":q.ids, "head":head, "floor":floor, "scanned":scanned,
        "missing":head-floor-scanned, "pending":pending, "rows":out.rows,
    }))
}

pub(super) async fn read(
    State(s): State<AppState>,
    Json(q): Json<Selection>,
) -> Result<Json<Value>, ApiError> {
    let ids: BTreeSet<_> = q.ids.iter().copied().collect();
    if ids.is_empty() || ids.len() > 1000 || ids.len() != q.ids.len() || ids.contains(&0) {
        return Err(ApiError(
            StatusCode::BAD_REQUEST,
            "Проверьте выбор жителей".into(),
        ));
    }
    if s.is_running() || q.world_id.trim().is_empty() || s.world_id.as_ref() != Some(&q.world_id) {
        return Err(ApiError(
            StatusCode::CONFLICT,
            "Сменился мир или идёт ход".into(),
        ));
    }
    let db = s.paths.db.clone();
    // Serialise with writes, verify the exact revision, report no internal errors
    // (serde/rusqlite diagnostics might include text from a private record).
    Ok(Json(
        s.query(Box::new(move |sim| {
            let w = &sim.world;
            if q.now_minutes != w.now.0
                || q.digest != format!("{:016x}", w.digest())
                || ids.iter().any(|id| !w.residents.contains_key(id))
            {
                return Err((StatusCode::CONFLICT, "Обновите список жителей".into()));
            }
            let result = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)
                .map_err(anyhow::Error::from)
                .and_then(|c| edition(&c, w, &q, &ids));
            result.map_err(|_| {
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "Хроника недоступна. Проверьте журнал или сократите выбор.".into(),
                )
            })
        }))
        .await?,
    ))
}

#[cfg(test)]
mod tests;
