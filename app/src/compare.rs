//! Compare two independent read-only snapshots without switching the live simulation.
use crate::app::{App, check_id, read_meta};
use aiworld_core::{beliefs, events::Event, time::SimTime, world::World};
use anyhow::{Result, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension};
use serde_json::{Value, json};
use std::collections::BTreeSet;

fn lineage(app: &App, id: &str) -> Result<BTreeSet<String>> {
    let mut seen = BTreeSet::new();
    let mut current = Some(id.to_owned());
    while let Some(key) = current {
        check_id(&key)?;
        if !seen.insert(key.clone()) {
            break;
        }
        current = read_meta(&app.world_dir(&key)).and_then(|m| m.parent);
    }
    Ok(seen)
}
fn open(app: &App, id: &str) -> Result<(Connection, SimTime)> {
    let c = Connection::open_with_flags(app.world_db(id), OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    c.execute_batch("BEGIN")?;
    let get = |key: &str| {
        c.query_row("SELECT value FROM meta WHERE key=?1", [key], |r| {
            r.get::<_, String>(0)
        })
        .optional()
    };
    ensure!(
        get("studio")?.as_deref() != Some("pending"),
        "Сначала подтвердите состав обеих линий"
    );
    let now = SimTime(
        get("now")?
            .ok_or_else(|| anyhow::anyhow!("Нет даты мира"))?
            .parse()?,
    );
    Ok((c, now))
}
fn person(w: &World, id: u32) -> Value {
    let Some(r) = w.residents.get(&id) else {
        return Value::Null;
    };
    let partner = r.partner.and_then(|n| w.residents.get(&n)).map(|x| &x.name);
    json!({"id":id,"name":r.name,"alive":r.alive,"age":r.age(w.now),"city":r.city,"job":r.profession,
        "cash":r.cash_minor as f64/100.,"mood":r.body.mood.round(),"health":r.body.health.round(),
        "partner":partner,"children":r.children.len(),"businesses":r.life.businesses_founded,
        "moves":r.life.moves,"beliefs":beliefs::derive(r).map(|b|b.score),"last":r.diary.last()})
}
pub fn compare(app: &App, left: &str, right: &str) -> Result<Value> {
    ensure!(left != right, "Выберите две разные линии");
    ensure!(
        !lineage(app, left)?.is_disjoint(&lineage(app, right)?),
        "Миры не имеют общего источника. Для сравнения судеб создайте ветку или копию."
    );
    let (a, ta) = open(app, left)?;
    let (b, tb) = open(app, right)?;
    let mut left_log = aiworld_core::replay::SavedReplay::read(&a)?;
    let mut right_log = aiworld_core::replay::SavedReplay::read(&b)?;
    let query = "SELECT t,payload,seq,kind FROM events ORDER BY seq";
    let mut qa = a.prepare(query)?;
    let mut qb = b.prepare(query)?;
    let mut ra = qa.query([])?;
    let mut rb = qb.query([])?;
    let mut wa = World::default();
    let mut wb = World::default();
    let mut shared = BTreeSet::new();
    let mut together = true;
    let mut last = None;
    let mut split = None;
    // Matching numbers are meaningful only for births in the common prefix.
    loop {
        let read = |rows: &mut rusqlite::Rows<'_>| -> Result<Option<(i64, String, i64, String)>> {
            Ok(rows
                .next()?
                .map(|r| Ok::<_, rusqlite::Error>((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)))
                .transpose()?)
        };
        let first = read(&mut ra)?;
        let second = read(&mut rb)?;
        if first.is_none() && second.is_none() {
            break;
        }
        // Preserve legacy lineage equality (time, payload and seq). The SQL kind
        // is carried only to validate the new private type, not to split old worlds.
        if together && first.as_ref().map(|x| (x.0, &x.1, x.2)) != second.as_ref().map(|x| (x.0, &x.1, x.2)) {
            together = false;
            split = first
                .iter()
                .chain(second.iter())
                .map(|x| x.0)
                .min()
                .map(|t| SimTime(t).date_string());
        }
        for (world, log, row) in [(&mut wa, &mut left_log, first), (&mut wb, &mut right_log, second)] {
            if let Some((t, raw, seq, kind)) = row {
                let event: Event = serde_json::from_str(&raw)?;
                event.check_alias_row(&kind)?;
                if together {
                    last = Some(SimTime(t).date_string());
                    if let Event::Born { id, .. } = &event {
                        shared.insert(*id);
                    }
                }
                log.apply(world, seq, SimTime(t), &event)?;
            }
        }
    }
    left_log.finish(&mut wa)?;
    right_log.finish(&mut wb)?;
    let mut rows = vec![];
    for &id in wa.residents.keys() {
        let one = person(&wa, id);
        let two = if shared.contains(&id) {
            person(&wb, id)
        } else {
            Value::Null
        };
        rows.push(json!({"left":one,"right":two}));
    }
    for &id in wb.residents.keys().filter(|id| !shared.contains(id)) {
        rows.push(json!({"left":null,"right":person(&wb,id)}));
    }
    let warning = if ta != tb || wa.seed != wb.seed {
        "Разные даты или seed: сравнение неоднозначно."
    } else {
        "У обычных сохранений неизвестен протокол. Различия не доказывают причинную связь."
    };
    Ok(
        json!({"warning":warning,"dates":[ta.date_string(),tb.date_string()],"shared":shared.len(),"last":last,"split":split,"rows":rows}),
    )
}

#[path = "../../lab/fork_lab/engine.rs"]
mod fork_lab;
pub use fork_lab::experiment;
