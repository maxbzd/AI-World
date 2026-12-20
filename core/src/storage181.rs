//! Owner opt-in path used by the ordinary resident dossier. Iterate newest
//! first so unrelated God rows cannot exhaust an arbitrary overfetch window.
use crate::{events::Event, time::SimTime};
use anyhow::{Context, Result};
use rusqlite::{Connection, params};

pub(crate) fn history(
    c: &Connection,
    id: u32,
    reflections: bool,
    limit: usize,
) -> Result<Vec<(SimTime, Event)>> {
    if limit == 0 {
        return Ok(Vec::new());
    }
    // Each arm has a naturally ordered index in ordinary R6 files. UNION ALL
    // retains distinct events with equal timestamps. One SQLite read snapshot.
    let mut stmt = c.prepare_cached(
        "SELECT seq,t,payload,kind,subject FROM events WHERE subject=?1 AND (?2 OR kind<>'reflected')
         AND kind NOT IN ('god','payday','living_costs','consumption')
         UNION ALL SELECT seq,t,payload,kind,subject FROM events WHERE kind='god' ORDER BY seq DESC",
    )?;
    let mut rows = stmt.query(params![id, reflections])?;
    let mut out = Vec::new();
    while let Some(r) = rows.next()? {
        let ev: Event =
            serde_json::from_str(r.get_ref(2)?.as_str()?).context("corrupt event payload")?;
        // SQLite projections can be damaged independently of the payload. A
        // mismatched subject must never display another resident's private row.
        anyhow::ensure!(
            r.get_ref(3)?.as_str()? == ev.kind() && r.get::<_, Option<u32>>(4)? == ev.subject(),
            "corrupt event envelope at seq {}", r.get::<_, i64>(0)?
        );
        if matches!(&ev, Event::God {targets,..} if !targets.contains(&id)) {
            continue;
        }
        out.push((SimTime(r.get(1)?), ev));
        if out.len() == limit {
            break;
        }
    }
    out.reverse();
    Ok(out)
}
