use super::*;
use crate::{events::Event, replay::SavedReplay, time::SimTime};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use std::{path::Path, time::Duration};

#[derive(Debug, Deserialize)]
#[serde(tag = "method", rename_all = "snake_case", deny_unknown_fields)]
pub enum Request {
    View {
        actor: u32,
    },
    Link {
        scope: String,
        id: i64,
    },
    Act {
        scope: String,
        actor: u32,
        key: String,
        world_rev: i64,
        rev: i64,
        op: Op,
    },
}
#[derive(Debug)]
struct Row {
    seq: i64,
    world: i64,
    t: i64,
    actor: u32,
    key: String,
    op: Op,
}
fn rows(c: &Connection) -> Result<Vec<Row>> {
    let table: bool = c.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='teamwork_135')",
        [],
        |r| r.get(0),
    )?;
    let bound: Option<String> = c
        .query_row(
            "SELECT value FROM meta WHERE key='teamwork_135_head'",
            [],
            |r| r.get(0),
        )
        .optional()?;
    if !table {
        ensure!(bound.is_none(), "Потерян журнал области");
        return Ok(vec![]);
    }
    let mut st =
        c.prepare("SELECT seq,native,minute,actor,request,op FROM teamwork_135 ORDER BY seq")?;
    let mut rr = st.query([])?;
    let mut out = vec![];
    while let Some(r) = rr.next()? {
        let s: String = r.get(5)?;
        let row = Row {
            seq: r.get(0)?,
            world: r.get(1)?,
            t: r.get(2)?,
            actor: r.get(3)?,
            key: r.get(4)?,
            op: serde_json::from_str(&s)?,
        };
        ensure!(
            row.seq == out.len() as i64 + 1 && row.t >= 0,
            "Разрыв журнала области"
        );
        out.push(row);
    }
    ensure!(
        Some(out.len() as i64) == bound.and_then(|s| s.parse().ok()),
        "Оборван журнал области"
    );
    Ok(out)
}
fn replay(c: &Connection, rows: &[Row]) -> Result<(World, Board, i64)> {
    let mut native = SavedReplay::read(c)?;
    let mut w = World::default();
    let mut b = Board::default();
    let mut rev = 0;
    let mut i = 0;
    let mut time = 0;
    let mut st = c.prepare("SELECT seq,t,payload FROM events ORDER BY seq")?;
    let mut rr = st.query([])?;
    while let Some(r) = rr.next()? {
        rev = r.get(0)?;
        let t = SimTime(r.get(1)?);
        let ev: Event = serde_json::from_str(r.get_ref(2)?.as_str()?)?;
        native.apply(&mut w, rev, t, &ev)?;
        b.reconcile(&w, Some((rev, t.0)));
        while i < rows.len() && rows[i].world == rev {
            let x = &rows[i];
            ensure!(x.t >= time, "Неверные часы области");
            b.apply(&w, x.actor, x.seq, x.t, &x.op)
                .with_context(|| format!("Несовместимая квитанция {}", x.seq))?;
            time = x.t;
            i += 1
        }
    }
    native.finish(&mut w)?;
    ensure!(
        i == rows.len() && time <= w.now.0,
        "Квитанция из другого состояния мира"
    );
    Ok((w, b, rev))
}
// A scope is a mix-up guard for trusted local owner tools, not an authentication secret.
fn scope(file: &Path, native_header: &str) -> Result<String> {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    file.canonicalize()?.hash(&mut h);
    native_header.hash(&mut h);
    let metadata = file.metadata()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        metadata.dev().hash(&mut h);
        metadata.ino().hash(&mut h);
    }
    // Creation time is supported on Windows NTFS and Linux statx. Never use
    // modification time: normal edits and the WAL checkpoint change it.
    if let Ok(created) = metadata.created() {
        created.hash(&mut h);
    }
    // Do not hash the current seed: a native fork can be reseeded after copying.
    Ok(format!("w135-{:016x}", h.finish()))
}
pub fn call(file: &Path, req: Request) -> Result<Value> {
    let write = matches!(&req, Request::Act { .. });
    let flags = if write {
        OpenFlags::SQLITE_OPEN_READ_WRITE
    } else {
        OpenFlags::SQLITE_OPEN_READ_ONLY
    };
    let mut conn = Connection::open_with_flags(file, flags | OpenFlags::SQLITE_OPEN_NO_MUTEX)?;
    conn.busy_timeout(Duration::from_secs(8))?;
    let tx = conn.transaction_with_behavior(if write {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    let pending: bool = tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
        [],
        |r| r.get(0),
    )?;
    ensure!(
        !pending,
        "Сначала завершите или отмените редактирование состава мира в студии"
    );
    let rows = rows(&tx)?;
    let (w, mut board, wr) = replay(&tx, &rows)?;
    let header: String =
        tx.query_row("SELECT payload FROM events WHERE seq=1", [], |r| r.get(0))?;
    let sc = scope(file, &header)?;
    let rev = rows.len() as i64;
    let result = match req {
        Request::View { actor } => {
            let mut v = board.view(&w, actor);
            v["scope"] = json!(sc);
            v["rev"] = json!(rev);
            v["world_rev"] = json!(wr);
            v["minute"] = json!(w.now.0);
            v
        }
        Request::Link { scope, id } => {
            ensure!(scope == sc, "Ссылка другого мира");
            board.public(id)?
        }
        Request::Act {
            scope,
            actor,
            key,
            world_rev,
            rev: expected,
            op,
        } => {
            ensure!(scope == sc, "Команда другого мира");
            ensure!(
                (1..=90).contains(&key.len())
                    && key
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b)),
                "Некорректный request_id"
            );
            if let Some(old) = rows.iter().find(|r| r.key == key) {
                ensure!(old.actor == actor && old.op == op, "Коллизия request_id");
                json!({"seq":old.seq,"replayed":true})
            } else {
                ensure!(
                    world_rev == wr && expected == rev,
                    "Состояние изменилось; перечитайте область"
                );
                board.apply(&w, actor, rev + 1, w.now.0, &op)?;
                if rev == 0 {
                    tx.execute_batch("CREATE TABLE teamwork_135(seq INTEGER PRIMARY KEY, native INTEGER NOT NULL, minute INTEGER NOT NULL, actor INTEGER NOT NULL, request TEXT NOT NULL UNIQUE, op TEXT NOT NULL)")?;
                }
                tx.execute(
                    "INSERT INTO teamwork_135 VALUES(?1,?2,?3,?4,?5,?6)",
                    params![
                        rev + 1,
                        wr,
                        w.now.0,
                        actor,
                        key,
                        serde_json::to_string(&op)?
                    ],
                )?;
                tx.execute(
                    "INSERT OR REPLACE INTO meta(key,value) VALUES('teamwork_135_head',?1)",
                    [(rev + 1).to_string()],
                )?;
                json!({"seq":rev+1,"replayed":false})
            }
        }
    };
    tx.commit()?;
    Ok(result)
}
