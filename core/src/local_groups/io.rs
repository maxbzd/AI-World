//! One native SQLite journal, one revision, one write transaction; no shadow currency.
use super::*;
use crate::{events::Event, replay::SavedReplay};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use std::path::Path;
const SCOPE: &str = "local121.scope";
const MODE: &str = "local121.on";
fn connect(db: &Path, write: bool) -> Result<Connection> {
    let c = Connection::open_with_flags(
        db,
        if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    c.busy_timeout(std::time::Duration::from_secs(5))?;
    Ok(c)
}
fn meta(c: &Connection, k: &str) -> Result<Option<String>> {
    Ok(
        c.query_row("select value from meta where key=?", [k], |r| r.get(0))
            .optional()?,
    )
}
fn stamp(c: &Connection) -> Result<(String, bool, i64, i64)> {
    let rev: i64 = c.query_row(
        "select seq from sqlite_sequence where name='events'",
        [],
        |r| r.get(0),
    )?;
    let now = meta(c, "now")?.context("Нет даты мира")?.parse()?;
    let scope=meta(c,SCOPE)?;
    let on=enabled(meta(c,MODE)?.as_deref(),scope.as_deref())?;
    Ok((
        scope.unwrap_or_default(),
        on,
        rev,
        now,
    ))
}
fn world(c: &Connection) -> Result<World> {
    let mut v = SavedReplay::read(c)?;
    let mut w = World::default();
    let mut st = c.prepare("select seq,t,kind,subject,payload from events order by seq")?;
    let mut rows = st.query([])?;
    while let Some(x) = rows.next()? {
        let t = SimTime(x.get(1)?);
        let ev: Event = serde_json::from_str(x.get_ref(4)?.as_str()?)?;
        ensure!(
            ev.kind() == x.get_ref(2)?.as_str()? && ev.subject() == x.get::<_, Option<u32>>(3)?,
            "Повреждён индекс журнала"
        );
        v.apply(&mut w, x.get(0)?, t, &ev)?
    }
    v.finish(&mut w)?;
    Ok(w)
}
pub fn switch(db: &Path, on: bool) -> Result<Value> {
    let mut c = connect(db, true)?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    world(&tx)?;
    stamp(&tx)?;
    if on {
        tx.execute(
            "insert or ignore into meta values(?,lower(hex(randomblob(16))))",
            [SCOPE],
        )?;
    }
    if on || meta(&tx, MODE)?.is_some() {
        tx.execute(
            "insert into meta values(?,?) on conflict(key) do update set value=excluded.value",
            params![MODE, if on { "1" } else { "0" }],
        )?;
    }
    let s = stamp(&tx)?;
    tx.commit()?;
    Ok(json!({"world":s.0,"enabled":s.1,"revision":s.2,"minute":s.3}))
}
pub fn rotate(db: &Path) -> Result<()> {
    let c = connect(db, true)?;
    c.execute(
        "update meta set value=lower(hex(randomblob(16))) where key=?",
        [SCOPE],
    )?;
    Ok(())
}
pub fn view(db: &Path, a: u32) -> Result<Value> {
    let mut c = connect(db, false)?;
    let tx = c.transaction()?;
    let (scope, on, rev, t) = stamp(&tx)?;
    let w = world(&tx)?;
    let mut out = json!({"world":scope,"enabled":on,"revision":rev,"minute":t,"payload_version":1,"people":w.residents.values().filter(|p|p.alive&&!p.real).map(|p|json!({"id":p.id,"name":p.name,"district":p.district})).collect::<Vec<_>>()});
    if on && a != 0 {
        out["view"] = w.local121.projection(&w, a, t)?
    }
    Ok(out)
}
pub fn act(db: &Path, r: Request) -> Result<Value> {
    let mut c = connect(db, true)?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let (scope, on, rev, t) = stamp(&tx)?;
    ensure!(
        on && r.world == scope,
        "Районный модуль выключен или выбран другой мир"
    );
    ensure!(!r.key.starts_with("sim:"), "Зарезервированный ключ");
    let w = world(&tx)?;
    if let Some((seq, old)) = w
        .local121
        .seen
        .get(&(r.world.clone(), r.actor, r.key.clone()))
    {
        ensure!(old == &r, "Ключ уже использован другой командой");
        return Ok(json!({"accepted":true,"reason":"already_committed","revision":rev,"event_refs":[{"world_id":scope,"kind":"local121","seq":seq}],"event":seq,"replayed":true,"charge":0,"cost_minutes":0,"minutes":0}));
    }
    ensure!(r.revision == rev, "Обновите состояние: мир изменился");
    let record = Ledger::proposed(&w, t, rev + 1, &r)?;
    let cost = record.spent;
    let minutes = record.minutes;
    let ev = Event::Local121 {
        record: Box::new(record),
    };
    tx.execute(
        "insert into events(t,kind,subject,payload) values(?,?,NULL,?)",
        params![t, ev.kind(), serde_json::to_string(&ev)?],
    )?;
    ensure!(tx.last_insert_rowid() == rev + 1, "Неверная граница");
    tx.commit()?;
    Ok(json!({"accepted":true,"reason":"committed","revision":rev+1,"event_refs":[{"world_id":scope,"kind":"local121","seq":rev+1}],"event":rev+1,"replayed":false,"charge":cost,"cost_minutes":minutes,"minutes":minutes}))
}
