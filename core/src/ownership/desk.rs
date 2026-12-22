//! A trusted local player chooses a fictional actor; this is not a remote identity service.
use super::*;
use crate::{events::Event, replay::SavedReplay};
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use std::{
    hash::{Hash, Hasher},
    path::Path,
    time::Duration,
};
#[derive(Deserialize)]
#[serde(tag = "method", rename_all = "snake_case", deny_unknown_fields)]
pub enum Request {
    View {
        actor: Who,
    },
    OpenAddress {
        scope: String,
        actor: Who,
        address: Id,
    },
    Export {
        scope: String,
        actor: Who,
        app: Id,
    },
    Act {
        scope: String,
        actor: Who,
        snapshot: String,
        expected_revision: Id,
        expected_minute: i64,
        request_id: String,
        op: Op,
    },
}
fn scope(path: &Path, raw: &str) -> Result<String> {
    let mut h = std::collections::hash_map::DefaultHasher::new();
    let p = path.canonicalize()?;
    p.hash(&mut h);
    raw.hash(&mut h);
    let m = p.metadata()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        m.dev().hash(&mut h);
        m.ino().hash(&mut h);
    }
    if let Ok(c) = m.created() {
        c.hash(&mut h);
    }
    Ok(format!("ownership-save:{:016x}", h.finish()))
}
pub fn call(path: &Path, q: Request) -> Result<Value> {
    let write = matches!(q, Request::Act { .. });
    ensure!(
        !write || std::env::var_os("AIWORLD_OWNERSHIP").is_none_or(|v| v != "0"),
        "ownership mutations disabled"
    );
    let mut c = Connection::open_with_flags(
        path,
        if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    c.busy_timeout(Duration::from_secs(4))?;
    let tx = c.transaction_with_behavior(if write {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    ensure!(
        !tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
            [],
            |r| r.get::<_, bool>(0)
        )?,
        "world not started"
    );
    let head: String = tx.query_row("SELECT payload FROM events WHERE seq=1", [], |r| r.get(0))?;
    let tag = scope(path, &head)?;
    let mut world = World::default();
    let mut rev = 0;
    // Optimistic concurrency token covers the actual history, not just its length.
    // It guards against accidentally applying a quote after an in-place restore.
    let mut history = std::collections::hash_map::DefaultHasher::new();
    let mut original_snapshot = None;
    let mut replay = SavedReplay::read(&tx)?;
    {
        let mut st = tx.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
        let mut rows = st.query([])?;
        while let Some(row) = rows.next()? {
            let seq: i64 = row.get(0)?;
            let t = SimTime(row.get(1)?);
            let bytes = row.get_ref(4)?.as_str()?;
            let e: Event = serde_json::from_str(bytes)?;
            if let (Request::Act { request_id, .. }, Event::Ownership154 { receipt }) = (&q, &e)
                && request_id == &receipt.key
            {
                original_snapshot = Some(format!("{:016x}", history.finish()));
            }
            seq.hash(&mut history);
            t.0.hash(&mut history);
            bytes.hash(&mut history);
            ensure!(
                e.kind() == row.get_ref(2)?.as_str()? && e.subject() == row.get(3)?,
                "journal index mismatch"
            );
            replay.apply(&mut world, seq, t, &e)?;
            rev = seq;
        }
    }
    replay.finish(&mut world)?;
    let v = match q {
        Request::View { actor } => {
            let mut x = view(&world, actor)?;
            x["scope"] = json!(tag);
            x["snapshot"] = json!(format!("{:016x}", history.finish()));
            x["revision"] = json!(rev);
            x
        }
        Request::OpenAddress {
            scope,
            actor,
            address,
        } => {
            ensure!(scope == tag, "wrong save");
            open_address(&world, actor, address)?
        }
        Request::Export { scope, actor, app } => {
            ensure!(scope == tag, "wrong save");
            export(&world, actor, app)?
        }
        Request::Act {
            scope,
            actor,
            snapshot,
            expected_revision,
            expected_minute,
            request_id,
            op,
        } => {
            ensure!(scope == tag, "wrong save");
            let now = world.now;
            if let Some((old_t, old)) = world.ownership.seen.get(&request_id) {
                ensure!(
                    original_snapshot.as_deref() == Some(snapshot.as_str())
                        && old.actor == actor
                        && old.op == op
                        && old.seq - 1 == expected_revision
                        && old_t.0 == expected_minute,
                    "request conflict"
                );
                json!({"accepted":true,"replayed":true,"seq":old.seq,"revision":rev,"charged_now_minor":0,"cost_minutes":0})
            } else {
                ensure!(
                    expected_revision == rev && expected_minute == now.0,
                    "stale revision or clock"
                );
                ensure!(
                    !matches!(
                        op,
                        Op::Accept {
                            approved_price: None,
                            ..
                        }
                    ),
                    "explicit quoted price required"
                );
                // A bound upstream work already has a licence authority; never charge a parallel fee.
                ensure!(
                    !matches!(op,Op::Launch{work:Some(_),monthly_fee,..} if monthly_fee!=0),
                    "upstream owns licence payment"
                );
                ensure!(
                    snapshot == format!("{:016x}", history.finish()),
                    "different saved continuation"
                );
                let seq = rev.checked_add(1).context("sequence exhausted")?;
                let payment = world
                    .ownership
                    .terms(&world, now, seq, &request_id, actor, &op)?;
                let mins = op.minutes();
                let e = Event::Ownership154 {
                    receipt: Box::new(Receipt {
                        seq,
                        key: request_id,
                        actor,
                        op,
                        payment,
                    }),
                };
                tx.execute(
                    "INSERT INTO events(t,kind,subject,payload) VALUES(?1,?2,?3,?4)",
                    params![now.0, e.kind(), e.subject(), serde_json::to_string(&e)?],
                )?;
                ensure!(tx.last_insert_rowid() == seq, "invalid journal position");
                json!({"accepted":true,"replayed":false,"seq":seq,"revision":seq,"charged_now_minor":payment.map_or(0,|p|p.minor),"cost_minutes":mins})
            }
        }
    };
    tx.commit()?;
    Ok(v)
}
