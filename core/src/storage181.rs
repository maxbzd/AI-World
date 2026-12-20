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

#[cfg(test)]
mod tests {
    use super::*;
    fn data() -> Connection {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT);
        CREATE INDEX events_kind ON events(kind,seq); CREATE INDEX events_subject ON events(subject,seq)").unwrap();
        for n in 1..=150 {
            let ids = if n <= 12 { vec![1,2] } else { vec![2] };
            let p = serde_json::json!({"type":"god","targets":ids,"ops":[],"note":format!("r{n}")}).to_string();
            c.execute("INSERT INTO events VALUES(?1,?2,'god',NULL,?3)", params![n, n%11,p]).unwrap();
        }
        c
    }
    #[test]
    fn overfetch_cannot_hide_relevant_history() {
        let c = data();
        let rows = history(&c, 1, true, 3).unwrap();
        assert_eq!(rows.len(),3);
        for (n,(t,e)) in (10..=12).zip(rows) {
            assert_eq!(t.0,n%11);
            assert!(matches!(e,Event::God{note,..} if note==format!("r{n}")));
        }
        assert!(history(&c,1,false,0).unwrap().is_empty());
        assert!(history(&c,3,true,10).unwrap().is_empty());
    }
    #[test]
    fn wrong_subject_or_kind_never_displays_a_neighbours_row() {
        let c=data();
        c.execute("UPDATE events SET kind='reflected',subject=1 WHERE seq=150", []).unwrap();
        assert!(history(&c,1,true,10).is_err());
        c.execute("UPDATE events SET kind='god',subject=1 WHERE seq=150", []).unwrap();
        assert!(history(&c,1,true,10).is_err());
        c.execute("UPDATE events SET kind='god',subject=NULL,payload='?' WHERE seq=150", []).unwrap();
        assert!(history(&c,1,true,10).is_err());
    }
}
