//! Private, read-only projection of existing R6 events. Never a second log.
//! No calls to the planner, judge, providers or the write/backup path.
use super::*;
use aiworld_core::{
    events::Event,
    life::Change,
    model::{Activity, Delta, Primitive, ResolvedAction},
    pack::Pack,
    time::SimTime,
    world::{World, editor::Field},
};
use anyhow::{Result, ensure};
use rusqlite::Connection;
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

const PAGE: usize = 12;
const NOT_FOUND: &str = "В этом журнале нет такой правки для выбранного жителя.";
// One replay at a time, including when a client closes the tab mid-read.
static REPLAY: tokio::sync::Semaphore = tokio::sync::Semaphore::const_new(1);

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Lookup {
    targets: Vec<u32>,
    revision: String,
    resident: u32,
    before: Option<i64>,
    seq: Option<i64>,
}

pub(crate) async fn history(
    State(s): State<AppState>,
    Json(req): Json<Lookup>,
) -> Result<Json<Value>, ApiError> {
    let Lookup {
        targets,
        revision: token,
        resident,
        before,
        seq,
    } = req;
    if !targets.contains(&resident)
        || seq.is_some_and(|n| n < 1)
        || before.is_some_and(|n| n < 1)
        || (seq.is_some() && before.is_some())
    {
        return Err(ApiError(StatusCode::BAD_REQUEST, NOT_FOUND.into()));
    }
    let stale = || {
        let (c, m) = conflict();
        ApiError(c, m)
    };
    if s.running.load(Ordering::SeqCst) {
        return Err(stale());
    }
    let epoch = s.editor_epoch;
    // Validate on the same queue and with the same revision as the editor.
    // Don't keep the simulator occupied while replaying an old receipt.
    let guard = || -> Job {
        let ids = targets.clone();
        let token = token.clone();
        Box::new(move |sim| {
            let bad = |e| (StatusCode::INTERNAL_SERVER_ERROR, e);
            sim.world
                .check_targets(&ids)
                .map_err(|e| (StatusCode::BAD_REQUEST, e.to_string()))?;
            if revision(sim, &ids, epoch).map_err(bad)? != token {
                return Err(conflict());
            }
            Ok(json!(sim.store.last_seq().map_err(|e| bad(e.to_string()))?))
        })
    };
    let head = s.query(guard()).await?.as_i64().ok_or_else(stale)?;
    let permit = if seq.is_some() {
        Some(REPLAY.try_acquire().map_err(|_| {
            ApiError(
                StatusCode::TOO_MANY_REQUESTS,
                "Дождитесь предыдущей проверки и повторите.".into(),
            )
        })?)
    } else {
        None
    };
    let pack = s.paths.pack.clone();
    let data = s
        .db(move |db| {
            let _permit = permit;
            read(db, &pack, head, resident, before, seq)
                .map_err(|_| "Не удалось проверить журнал. История не изменена.".to_owned())
        })
        .await?
        .ok_or_else(stale)?;
    if s.running.load(Ordering::SeqCst) || s.query(guard()).await?.as_i64() != Some(head) {
        return Err(stale());
    }
    if data.is_null() {
        return Err(ApiError(StatusCode::NOT_FOUND, NOT_FOUND.into()));
    }
    Ok(Json(data))
}

fn read(
    db: &Path,
    pack: &Path,
    head: i64,
    id: u32,
    before: Option<i64>,
    seq: Option<i64>,
) -> Result<Option<Value>> {
    let mut c = events_db::open(db)?;
    let tx = c.transaction()?;
    let last: i64 = tx.query_row("SELECT coalesce(max(seq),0) FROM events", [], |r| r.get(0))?;
    if last != head {
        return Ok(None);
    }
    if let Some(seq) = seq {
        let mut st = tx.prepare("SELECT t,payload FROM events WHERE seq=? AND kind='god'")?;
        let mut rows = st.query([seq])?;
        if let Some(row) = rows.next()? {
            let ev: Event = serde_json::from_str(row.get_ref(1)?.as_str()?)?;
            if let Some((count, changes)) = edit(&ev, id) {
                let pack = Pack::load(pack)?;
                let receipt = detail(&tx, &pack, id, seq, count, changes)?;
                return Ok(Some(receipt));
            }
        }
        return Ok(Some(Value::Null));
    }
    // Filter targets BEFORE paginating: subject is NULL for group events.
    let mut st = tx.prepare(
        "SELECT seq,t,payload FROM events WHERE kind='god' AND seq < ? ORDER BY seq DESC",
    )?;
    let mut rows = st.query([before.unwrap_or(i64::MAX)])?;
    let mut page = vec![];
    let mut next = None;
    let mut cursor = None;
    while let Some(row) = rows.next()? {
        let ev: Event = serde_json::from_str(row.get_ref(2)?.as_str()?)?;
        let Some((count, changes)) = edit(&ev, id) else {
            continue;
        };
        if page.len() == PAGE {
            next = cursor;
            break;
        }
        let seq: i64 = row.get(0)?;
        cursor = Some(seq);
        page.push(
            json!({"seq":seq,"date":adapter::format_time(row.get(1)?),"count":count,
            "keys":changes.keys().take(3).collect::<Vec<_>>(),"size":changes.len()}),
        );
    }
    Ok(Some(json!({"resident":id,"entries":page,"before":next})))
}

fn edit(ev: &Event, id: u32) -> Option<(usize, Changes)> {
    let Event::God { targets, ops, .. } = ev else {
        return None;
    };
    if !targets.contains(&id) {
        return None;
    }
    let changes = match ops.as_slice() {
        [GodOp::Edit { changes }] => changes.clone(),
        // This editor command is persisted in the older Meeting representation.
        [GodOp::Meeting { .. }] => [("meeting".into(), Value::Null)].into(),
        _ => return None,
    };
    Some((targets.len(), changes))
}

type Fields = BTreeMap<String, Field>;
fn snapshot(world: &World, pack: &Pack, id: u32) -> Result<Fields> {
    Ok(world
        .editor_fields(pack, &[id])?
        .into_iter()
        .map(|f| (f.key.clone(), f))
        .collect())
}

fn rows(before: &Fields, after: &Fields, later: Option<&Fields>, changes: &Changes) -> Vec<Value> {
    let mut rows = vec![];
    let topic = after.get("field").and_then(|field| field.value.as_str());
    let skill = changes.contains_key("skill");
    let exercise = topic.is_some_and(|key| changes.contains_key(&format!("practice.{key}")));
    let keys = before
        .keys()
        .chain(after.keys())
        .chain(changes.keys())
        .collect::<BTreeSet<_>>();
    for key in keys {
        let old = before.get(key);
        let new = after.get(key);
        let explicit = changes.contains_key(key);
        let different = old.map(|f| &f.value) != new.map(|f| &f.value);
        // A linked value staying flat matters too (cap, empty account,
        // already read whisper). Don't "recreate" historical net worth:
        // its transient price_level is not stored in the event log.
        let ceiling = matches!(key.as_str(), "practice_ceiling" | "practice_cases");
        // These two counters describe the current working topic. A job
        // switch must not turn another topic's count into a gain or loss.
        if ceiling && old.map(|f| &f.label) != new.map(|f| &f.label) {
            continue;
        }
        let relevant = match key.as_str() {
            "practice_ceiling" | "practice_cases" => skill || exercise,
            "earnings" => changes
                .keys()
                .any(|k| matches!(k.as_str(), "wage" | "schedule" | "profession")),
            k if skill
                && k.strip_prefix("practice.")
                    .is_some_and(|t| Some(t) == topic) =>
            {
                true
            }
            "effective" => changes.keys().any(|k| {
                matches!(
                    k.split('.').next(),
                    Some("skill" | "field" | "profession" | "practice" | "theory" | "error")
                )
            }),
            "cash" => changes.contains_key("add") || changes.contains_key("shock"),
            "portrait.memories" => {
                changes.contains_key("memory") || changes.contains_key("meeting")
            }
            "postal" => changes.contains_key("whisper"),
            _ => false,
        };
        if key == "worth" || (!explicit && !different && !relevant) {
            continue;
        }
        let field = old.or(new);
        let label = field.map_or("Встреча", |f| f.label.as_str());
        let action = matches!(
            key.as_str(),
            "add"
                | "shock"
                | "gift"
                | "tier"
                | "illness"
                | "peer"
                | "closeness"
                | "whisper"
                | "meeting"
                | "memory"
        );
        // Array indices can point at a DIFFERENT visa, item or condition after removal.
        let unstable = matches!(
            key.split('.').next(),
            Some("visa" | "stay" | "item" | "condition")
        );
        let next = later
            .and_then(|f| f.get(key))
            .filter(|f| !ceiling || f.label == label);
        rows.push(json!({
            "key":key, "label":label, "hint":field.map_or("",|f|f.hint),
            "explicit":explicit,"changed":different,"action":action,"unstable":unstable,
            "before":old.map(|f|&f.value),
            "after":if unstable{None}else{new.map(|f|&f.value)},
            "next":if unstable{None}else{next.map(|f|&f.value)},
            "requested":if matches!(key.as_str(),"whisper"|"memory"|"meeting"){None}else{changes.get(key)},
            "missing":next.is_none()
        }));
    }
    rows.sort_by_key(|row| row["explicit"] != true);
    rows
}

fn action(a: &ResolvedAction, id: u32, seq: i64, t: SimTime) -> Value {
    // Never return the raw primitive, message, diary, model response or other residents' deltas.
    let mut player = false;
    let mut sessions = vec![];
    for (who, d) in &a.effects {
        if *who != id {
            continue;
        }
        if let Delta::Life { record } = d {
            match record.as_ref() {
                Change::Played { .. } => player = true,
                Change::Session {
                    entry,
                    skill: Some(_),
                    ..
                } => sessions.push(json!({
                    "subject":entry.subject,"activity":entry.activity,"change":entry.change,
                    "minutes":entry.minutes,"note":entry.note,
                })),
                _ => {}
            }
        }
    }
    let kind = json!(a.primitive)["kind"].clone();
    let study = matches!(&a.primitive,Primitive::Leisure{choice}
        if matches!(choice.activity.as_str(),"practice"|"book"|"course"|"video"|"mentor"|"conference"));
    let label = match &a.primitive {
        Primitive::Leisure { choice } => Some(choice.label()),
        Primitive::SpendTime { activity, .. } => Some(
            match activity {
                Activity::Sleep => "Сон",
                Activity::Exercise => "Упражнения",
                Activity::Socialize => "Общение",
                Activity::Relax => "Отдых",
                Activity::WorkExtra => "Подработка",
                Activity::Study => "Учёба",
                Activity::JobSearch => "Поиск работы",
            }
            .to_owned(),
        ),
        _ => None,
    };
    let refusal = if !a.ok && matches!(&a.primitive, Primitive::Leisure { .. }) {
        Some(&a.note)
    } else {
        None
    };
    json!({"seq":seq,"date":adapter::format_time(t.0),"kind":kind,"label":label,
        "player":player,"study":study,"ok":a.ok,"minutes":a.minutes,"refusal":refusal,"sessions":sessions})
}

fn detail(
    c: &Connection,
    pack: &Pack,
    id: u32,
    seq: i64,
    count: usize,
    changes: Changes,
) -> Result<Value> {
    let mut world = World::default();
    let mut st = c.prepare("SELECT seq,t,payload FROM events ORDER BY seq")?;
    let mut stream = st.query([])?;
    let mut previous = 0;
    let mut before = None;
    let mut after = None;
    let mut date = None;
    let mut turn = None;
    let mut actions = vec![];
    let mut other_edits = vec![];
    let mut prior_actions = 0;
    let mut last = None;
    let mut next_clock = None;
    // Event order is authoritative even where a planned step has a later clock.
    while let Some(row) = stream.next()? {
        let n: i64 = row.get(0)?;
        ensure!(n == previous + 1, "journal gap");
        previous = n;
        let at = SimTime(row.get(1)?);
        let ev: Event = serde_json::from_str(row.get_ref(2)?.as_str()?)?;
        if let Event::WorldCreated { pack_hash, .. } = &ev {
            ensure!(pack.hash == *pack_hash, "pack changed");
        }
        // In Sim::reflect an intent and the optional routine follow Reflected
        // as a contiguous block. A stand-alone act_now is NOT a new decision.
        if let Some(expected) = next_clock {
            // A later manual action can be adjacent in SQLite, even when the
            // next block starts days later. Sim advances its local clock by
            // the exact sum of the resolved steps, including refusals.
            if at != expected || !matches!(&ev,Event::ActionResolved{id:who,..} if *who==id) {
                break;
            }
        }
        if n == seq {
            world.now = at;
            date = Some(adapter::format_time(at.0));
            before = Some(snapshot(&world, pack, id)?);
        }
        world.apply(at, &ev);
        if n == seq {
            after = Some(snapshot(&world, pack, id)?);
        }
        if n <= seq {
            continue;
        }
        match &ev {
            Event::Reflected {
                id: who, source, ..
            } if *who == id => {
                next_clock = Some(at);
                turn = Some(json!({"seq":n,"date":adapter::format_time(at.0),
                    "source":match source.as_deref(){Some("player")=>"player",Some("mock-v1")=>"mock",_=>"other"}}));
            }
            Event::ActionResolved {
                id: who,
                actions: resolved,
                ..
            } if *who == id => {
                if turn.is_some() {
                    next_clock = Some(at.plus_minutes(resolved.iter().map(|a| a.minutes).sum()));
                    actions.extend(resolved.iter().map(|a| action(a, id, n, at)));
                } else {
                    prior_actions += resolved.len();
                }
            }
            Event::God { targets, .. } if targets.contains(&id) => other_edits.push(n),
            _ => {}
        }
        if turn.is_some() {
            world.now = at;
            last = Some(n);
        }
    }
    let later = if turn.is_some() {
        Some(snapshot(&world, pack, id)?)
    } else {
        None
    };
    let (Some(before), Some(after)) = (before, after) else {
        anyhow::bail!("missing edit")
    };
    let fields = rows(&before, &after, later.as_ref(), &changes);
    Ok(
        json!({"seq":seq,"date":date,"resident":id,"count":count,"fields":fields,
        "turn":turn,"last":last,"actions":actions,"other_edits":other_edits,"prior_actions":prior_actions}),
    )
}

#[cfg(test)]
mod tests;
