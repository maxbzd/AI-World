//! Host-only request path. Open the selected, paused copy afresh under the
//! writer lock. Returning a reply never precedes a successful commit.
use super::*;
use crate::{events::Event, pack::Pack, replay::SavedReplay};
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use std::path::Path;

#[derive(Debug, Serialize)]
pub struct Catalog {
    pub simulation: bool,
    pub currency: &'static str,
    pub services: [(Service, &'static str); 3],
    pub world_id: String,
    pub now_minute: SimTime,
    pub revision: i64,
    pub quotes: Vec<Quote>,
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Outcome {
    pub accepted: bool,
    pub reason: &'static str,
    pub event_refs: Vec<i64>,
    pub revision: i64,
    pub cost_minutes: i64,
    pub actor_change_minor: i64,
}

// Local file/session guard, not authentication or a cross-machine world ID.
// New paths, reseeds and (on Unix) replacement files invalidate outstanding requests.
fn scope(db: &Path, w: &World) -> Result<String> {
    let path = db.canonicalize()?;
    let id = mix(fnv1a(path.as_os_str().as_encoded_bytes()), w.seed);
    #[cfg(unix)]
    let id = {
        use std::os::unix::fs::MetadataExt;
        let m = path.metadata()?;
        mix(id, mix(m.dev(), m.ino()))
    };
    Ok(format!("{id:016x}"))
}

fn load(c: &Connection, pack: &Pack) -> Result<(World, i64)> {
    ensure!(
        !c.query_row(
            "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
            [],
            |r| r.get::<_, bool>(0)
        )?,
        "Сначала запустите мир"
    );
    let mut replay = SavedReplay::read(c)?;
    let mut w = World::default();
    let mut rev = 0;
    let mut st = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = st.query([])?;
    while let Some(row) = rows.next()? {
        let ev: Event = serde_json::from_str(row.get_ref(4)?.as_str()?)?;
        rev = row.get(0)?;
        if let Event::WorldCreated { pack_hash, .. } = &ev {
            ensure!(*pack_hash == pack.hash, "Другой пакет мира");
        }
        ensure!(
            row.get_ref(2)?.as_str()? == ev.kind() && row.get::<_, Option<u32>>(3)? == ev.subject(),
            "Повреждён указатель на событие №{rev}"
        );
        replay.apply(&mut w, rev, SimTime(row.get(1)?), &ev)?;
    }
    replay.finish(&mut w)?;
    Ok((w, rev))
}

pub fn search(db: &Path, pack: &Pack, filter: &Filter) -> Result<Catalog> {
    let mut c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    let (w, revision) = load(&tx, pack)?;
    Ok(Catalog {
        simulation: true,
        currency: "UAH",
        services: [Service::Airbnb, Service::Booking, Service::Classifieds].map(|s| (s, s.label())),
        world_id: scope(db, &w)?,
        now_minute: w.now,
        revision,
        quotes: w.housing.quotes(&w, filter)?,
    })
}

/// The host supplies the authenticated actor independently of the command.
/// None = observe only. Commands are instantaneous God interventions; no
/// fictitious travel minutes or second charge on the R6 scheduler.
pub fn submit(
    db: &Path,
    pack: &Pack,
    authority: Option<u32>,
    request: Request,
    confirm: bool,
) -> Result<Outcome> {
    ensure!(
        authority == Some(request.actor),
        "Нет разрешения действовать от лица этого жителя"
    );
    let mut c = Connection::open_with_flags(
        db,
        if confirm {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    let tx = c.transaction_with_behavior(if confirm {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    let (w, revision) = load(&tx, pack)?;
    ensure!(scope(db, &w)? == request.world_id, "Открыт другой мир");
    if let Some((seq, prev, amount)) = w.housing.receipts.get(&request.request_id) {
        ensure!(*prev == request, "Ключ использован для другой команды");
        return Ok(Outcome {
            accepted: true,
            reason: "replayed",
            event_refs: vec![*seq],
            revision,
            cost_minutes: 0,
            actor_change_minor: *amount,
        });
    }
    let actor_change_minor = w.housing.change(&w, w.now, revision, &request)?;
    if !confirm {
        return Ok(Outcome {
            accepted: false,
            reason: "preview",
            event_refs: vec![],
            revision,
            cost_minutes: 0,
            actor_change_minor,
        });
    }
    let seq = revision.checked_add(1).context("Журнал заполнен")?;
    let event = Event::HousingV1 {
        record: Box::new(Record::Order {
            request,
            actor_change_minor,
        }),
    };
    tx.execute(
        "INSERT INTO events (t,kind,subject,payload) VALUES (?1,?2,?3,?4)",
        params![
            w.now.0,
            event.kind(),
            event.subject(),
            serde_json::to_string(&event)?
        ],
    )?;
    ensure!(tx.last_insert_rowid() == seq, "Номер записи изменился");
    if let Event::HousingV1 { record } = &event {
        tx.execute(
            "INSERT OR REPLACE INTO meta(key,value) VALUES (?1,?2)",
            params![SEAL, w.housing.chain(w.now, record).to_string()],
        )?;
    }
    tx.commit()?;
    Ok(Outcome {
        accepted: true,
        reason: "applied",
        event_refs: vec![seq],
        revision: seq,
        cost_minutes: 0,
        actor_change_minor,
    })
}
