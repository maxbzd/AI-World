//! №116. Optional, local in-world mail. The sole event clock/sequence is the game SQLite journal.
//! The neutral native receipt has a private 1:1 extension in the same transaction/SQLite file.
//! Public feeds, dossiers and human-readable exports therefore never receive an email body.
pub mod model;
use crate::{events::Event, time::SimTime, world::World};
use anyhow::{Context, Result, ensure};
use model::{Mail, Request};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path};

const MODE: &str = "mail116.enabled";
const SCOPE: &str = "mail116.scope";
const MARK: &str = "Личная почта мира / 116:";
#[derive(Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Input {
    Status,
    Switch {
        on: bool,
    },
    View {
        world_id: String,
        actor: u32,
        #[serde(default = "all")]
        filter: String,
        #[serde(default)]
        query: String,
        #[serde(default)]
        before: Option<i64>,
        #[serde(default)]
        limit: Option<usize>,
    },
    Act {
        request: Request,
    },
}
fn all() -> String {
    "all".into()
}
pub fn writable(input: &Input) -> bool {
    matches!(input, Input::Switch { .. } | Input::Act { .. })
}
fn get(c: &Connection, k: &str) -> Result<Option<String>> {
    Ok(
        c.query_row("SELECT value FROM meta WHERE key=?", [k], |r| r.get(0))
            .optional()?,
    )
}
fn set(c: &Connection, k: &str, v: &str) -> Result<()> {
    c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",params![k,v])?;
    Ok(())
}
fn token(c: &Connection) -> Result<String> {
    Ok(c.query_row("SELECT lower(hex(randomblob(16)))", [], |r| r.get(0))?)
}
fn clock(c: &Connection) -> Result<i64> {
    get(c, "now")?
        .context("Нет даты")?
        .parse()
        .context("Неверная дата")
}
pub(crate) fn enabled(c: &Connection) -> Result<bool> {
    Ok(get(c, MODE)?.as_deref() == Some("1"))
}
fn rev(c: &Connection) -> Result<i64> {
    let (hi,max,count):(i64,i64,i64)=c.query_row("SELECT (SELECT seq FROM sqlite_sequence WHERE name='events'),max(seq),count(*) FROM events",[],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    ensure!(count > 0 && count == max && hi == max, "Журнал повреждён");
    Ok(max)
}
fn stamp(c: &Connection) -> Result<Value> {
    Ok(json!({"world_id":get(c,SCOPE)?,"enabled":enabled(c)?,"revision":rev(c)?,"now":clock(c)?}))
}
fn state(c: &Connection, now: i64) -> Result<(World, Mail)> {
    let mut w = World::default();
    let mut m = Mail::default();
    let mut privs = BTreeMap::<i64, (String, String)>::new();
    if let Some(_) = get(c, SCOPE)? {
        let mut st = c.prepare("SELECT seq,token,request FROM mail116_private ORDER BY seq")?;
        for r in st.query_map([], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))? {
            let (seq, k, raw) = r?;
            privs.insert(seq, (k, raw));
        }
    }
    let mut replay = crate::replay::SavedReplay::read_for_mail_turn(c, SimTime(now))?;
    let mut st = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = st.query([])?;
    while let Some(row) = rows.next()? {
        let s: i64 = row.get(0)?;
        let at: i64 = row.get(1)?;
        let kind: String = row.get(2)?;
        let subject: Option<i64> = row.get(3)?;
        let raw: String = row.get(4)?;
        let e: Event = serde_json::from_str(&raw)?;
        ensure!(
            kind == e.kind() && subject == e.subject().map(i64::from),
            "Неверный индекс события №{s}"
        );
        if let Event::God { targets, ops, note } = &e {
            if let Some(mark) = note.strip_prefix(MARK).filter(|v| {
                targets.is_empty()
                    && ops.is_empty()
                    && v.len() == 32
                    && v.bytes()
                        .all(|b| b.is_ascii_digit() || matches!(b, b'a'..=b'f'))
            }) {
                let (saved, body) = privs
                    .remove(&s)
                    .context("Отсутствует закрытая часть квитанции")?;
                ensure!(saved == mark && saved.len() == 32, "Неверный маркер");
                let r: Request = serde_json::from_str(&body)?;
                m.apply(&w, s, at, &r)?;
            }
        }
        replay.apply(&mut w, s, SimTime(at), &e)?;
        m.retire_roles(&w);
    }
    ensure!(privs.is_empty(), "Лишние закрытые записи");
    replay.finish(&mut w)?;
    Ok((w, m))
}
fn save(c: &Connection, w: &World, m: &mut Mail, at: i64, r: &Request) -> Result<Value> {
    let scope = get(c, SCOPE)?.context("Режим не включён")?;
    ensure!(
        enabled(c)? && r.world_id == scope,
        "Мир или режим изменился"
    );
    let current = rev(c)?;
    if let Some((old, seq)) = m.seen.get(&(scope, r.actor, r.key.clone())) {
        ensure!(old == r, "Этот ключ уже использован другой командой");
        return Ok(
            json!({"status":"replayed","event":seq,"revision":current,"cost_minutes":0,"cost_minor":0}),
        );
    }
    ensure!(r.revision == current, "Мир изменился, перечитайте его");
    let next = current.checked_add(1).context("Журнал переполнен")?;
    m.apply(w, next, at, r)?;
    let k = format!("{next:032x}");
    let e = receipt(&k);
    c.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES(?,'god',NULL,?)",
        params![at, serde_json::to_string(&e)?],
    )?;
    ensure!(c.last_insert_rowid() == next, "Конфликт ревизии");
    c.execute(
        "INSERT INTO mail116_private(seq,token,request) VALUES(?,?,?)",
        params![next, k, serde_json::to_string(r)?],
    )?;
    Ok(json!({"status":"committed","event":next,"revision":next,"cost_minutes":0,"cost_minor":0}))
}
fn receipt(key: &str) -> Event {
    Event::God {
        targets: vec![],
        ops: vec![],
        note: format!("{MARK}{key}"),
    }
}
pub fn execute(db: &Path, input: Input) -> Result<Value> {
    let write = writable(&input);
    let mut c = Connection::open_with_flags(
        db,
        if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    c.busy_timeout(std::time::Duration::from_secs(6))?;
    let tx = c.transaction_with_behavior(if write {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    let out = match input {
        Input::Status => {
            let mut v = stamp(&tx)?;
            let mut st=tx.prepare("SELECT subject,json_extract(payload,'$.name') FROM events b WHERE kind='born' AND NOT EXISTS (SELECT 1 FROM events d WHERE d.kind='died' AND d.subject=b.subject) ORDER BY seq")?;
            let residents = st
                .query_map([], |r| {
                    Ok(json!({"id":r.get::<_,u32>(0)?,"name":r.get::<_,String>(1)?}))
                })?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            v["people"] = json!(residents);
            v
        }
        Input::Switch { on } => {
            if on {
                state(&tx, clock(&tx)?)?;
                tx.execute_batch("CREATE TABLE IF NOT EXISTS mail116_private(seq INTEGER PRIMARY KEY,token TEXT NOT NULL UNIQUE,request TEXT NOT NULL); CREATE INDEX IF NOT EXISTS mail116_actor_kind ON mail116_private(json_extract(request,'$.actor'),json_extract(request,'$.op.kind'),seq);")?;
                if get(&tx, SCOPE)?.is_none() {
                    set(&tx, SCOPE, &token(&tx)?)?;
                }
            }
            if on || get(&tx, MODE)?.is_some() {
                set(&tx, MODE, if on { "1" } else { "0" })?;
            }
            stamp(&tx)?
        }
        Input::View {
            world_id,
            actor,
            filter,
            query,
            before,
            limit,
        } => {
            ensure!(
                enabled(&tx)? && get(&tx, SCOPE)?.as_deref() == Some(world_id.as_str()),
                "Мир или режим изменился"
            );
            let now = clock(&tx)?;
            let (w, m) = state(&tx, now)?;
            let mut v = m.view(
                &w,
                actor,
                &filter,
                &query,
                now,
                before,
                limit.unwrap_or(200),
            )?;
            v["stamp"] = stamp(&tx)?;
            v
        }
        Input::Act { request } => {
            ensure!(!request.key.starts_with("weekly:"), "Служебный ключ");
            let now = clock(&tx)?;
            let (w, mut m) = state(&tx, now)?;
            save(&tx, &w, &mut m, now, &request)?
        }
    };
    tx.commit()?;
    Ok(out)
}
pub(crate) fn rotate(c: &Connection) -> Result<()> {
    if get(c, SCOPE)?.is_some() {
        set(c, SCOPE, &token(c)?)?;
    }
    Ok(())
}
pub fn rotate_file(db: &Path) -> Result<()> {
    let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_WRITE)?;
    rotate(&c)
}
/// One optional decision in the native weekly transaction. Never send text to an external model.
pub(crate) fn weekly(c: &Connection, a: u32, at: i64) -> Result<Option<Event>> {
    let auto:Option<bool>=c.query_row("SELECT json_extract(request,'$.op.on') FROM mail116_private WHERE json_extract(request,'$.actor')=? AND json_extract(request,'$.op.kind')='auto' ORDER BY seq DESC LIMIT 1",[a],|row|row.get(0)).optional()?;
    if auto != Some(true) {
        return Ok(None);
    }
    let (w, mut m) = state(c, at)?;
    if let Some(op) = m.next_auto(&w, a, at) {
        let r = Request {
            world_id: get(c, SCOPE)?.context("Нет области")?,
            actor: a,
            revision: rev(c)?,
            key: format!("weekly:{a}:{at}"),
            op,
        };
        let result = save(c, &w, &mut m, at, &r)?;
        if result["status"] == "committed" {
            let seq = result["event"].as_i64().context("Нет квитанции")?;
            return Ok(Some(receipt(&format!("{seq:032x}"))));
        }
    }
    Ok(None)
}
