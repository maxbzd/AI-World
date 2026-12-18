//! Owner-only inspector snapshot for a stopped, fictional R6 save copy.
//! SQLite may need writable WAL/SHM sidecars beside the read-only main file.
//! No listening port, simulation commands or network I/O.
use aiworld_core::{
    events::Event,
    model::{Delta, Primitive},
    replay::SavedReplay,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, Error, ErrorCode, OpenFlags, ffi};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

const LIMIT: usize = 400;
const INVALID_SAVE: &str = "Не удалось проверить мир, права или версию. Снимок не создан.";
const OPEN_FAILED: &str = "SQLite не может открыть сохранение. Проверьте путь и доступ на чтение файла, а также возможность записи WAL/SHM в его каталоге. Снимок не создан.";
const SIDECAR_FAILED: &str = "SQLite не может открыть или подготовить файлы WAL/SHM рядом с сохранением. Остановите игру и используйте согласованную копию в каталоге, доступном для записи. Не удаляйте действующий WAL. Снимок не создан.";

fn snapshot_diagnostic(error: anyhow::Error) -> anyhow::Error {
    // Do not disclose paths, schema contents, reader identities or raw SQLite errors.
    // Classify the first SQL failure even if a checked read adds context.
    let sqlite = error.chain().find_map(|e| match e.downcast_ref::<Error>() {
        Some(Error::SqliteFailure(code, _)) => Some(*code),
        _ => None,
    });
    let message = match sqlite {
        Some(code) => match code.extended_code.get() {
            ffi::SQLITE_READONLY_DIRECTORY
            | ffi::SQLITE_READONLY_CANTINIT
            | ffi::SQLITE_READONLY_CANTLOCK
            | ffi::SQLITE_READONLY_RECOVERY
            | ffi::SQLITE_READONLY_ROLLBACK
            | ffi::SQLITE_CANTOPEN_DIRTYWAL
            | ffi::SQLITE_IOERR_SHMOPEN
            | ffi::SQLITE_IOERR_SHMSIZE
            | ffi::SQLITE_IOERR_SHMLOCK
            | ffi::SQLITE_IOERR_SHMMAP => SIDECAR_FAILED,
            _ if code.code == ErrorCode::CannotOpen => OPEN_FAILED,
            _ => INVALID_SAVE,
        },
        None => INVALID_SAVE,
    };
    anyhow::anyhow!(message)
}

fn snapshot(path: &Path, reader: Option<u32>) -> Result<Value> {
    // No URI handling or writable Store::open. The projections and all
    // checks have a single SQLite read snapshot, including the WAL.
    let c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    c.execute_batch("PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; BEGIN;")?;
    let ready: bool = c.query_row(
        "SELECT NOT EXISTS (SELECT 1 FROM meta
        WHERE key='studio' AND value='pending')",
        [],
        |r| r.get(0),
    )?;
    ensure!(ready);
    let mut replay = SavedReplay::read(&c)?;
    let mut world = World::default();
    let mut records = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = records.query([])?;
    let mut revision = 0;
    while let Some(row) = rows.next()? {
        revision = row.get::<_, i64>(0)?;
        let e: Event = serde_json::from_str(row.get_ref(4)?.as_str()?)?;
        ensure!(
            row.get_ref(2)?.as_str()? == e.kind() && row.get::<_, Option<u32>>(3)? == e.subject()
        );
        replay.apply(&mut world, revision, SimTime(row.get(1)?), &e)?;
    }
    drop(rows); // End the first streaming cursor before the second pass.
    replay.finish(&mut world)?;
    ensure!(world.residents.values().all(|r| !r.real));
    if let Some(r) = reader {
        ensure!(world.residents.get(&r).is_some_and(|x| x.alive));
    }
    let now = world.now.0;
    let posts: BTreeMap<_, _> = world
        .posts
        .iter()
        .filter(|p| p.at.0 <= now)
        .map(|p| (p.id, p))
        .collect();
    ensure!(
        posts.len() <= LIMIT && posts.len() == world.posts.iter().filter(|p| p.at.0 <= now).count()
    );
    let mut seqs = BTreeMap::new();
    let mut links = BTreeMap::new();
    let mut actions = Vec::new();
    let mut archive = Vec::new();
    let mut world_id = None;
    let mut rows = records.query([])?;
    while let Some(row) = rows.next()? {
        let seq = row.get::<_, i64>(0)?;
        let t = row.get::<_, i64>(1)?;
        if t > now || !matches!(row.get_ref(2)?.as_str()?, "effects" | "action_resolved") {
            continue;
        }
        let e: Event = serde_json::from_str(row.get_ref(4)?.as_str()?)?;
        let mut deltas = vec![];
        match &e {
            Event::ActionResolved {
                id: actor,
                actions: done,
                ..
            } => {
                for a in done.iter().filter(|a| a.ok) {
                    for (owner, d) in &a.effects {
                        if let Delta::Post {
                            id, text, topic, ..
                        } = d
                        {
                            if let Some(p) = posts.get(id) {
                                ensure!(
                                    matches!(&a.primitive, Primitive::Post { .. })
                                        && owner == actor
                                        && *actor == p.author
                                        && p.at.0 == t
                                        && p.text == *text
                                        && p.topic == *topic
                                );
                                ensure!(seqs.insert(*id, seq).is_none());
                            }
                        }
                        deltas.push(d);
                    }
                    if Some(*actor) == reader {
                        if let (Some(src), Primitive::Follow { who }) =
                            (&a.follow_origin, &a.primitive)
                        {
                            if let Some(&source) = seqs.get(&src.post) {
                                archive.push(json!({"seq":seq,"at":t,"author":who,"post":src.post,
                                    "source_seq":source,"published":src.published.0}));
                            }
                        }
                    }
                }
            }
            Event::Effects { effects, .. } => deltas.extend(effects.iter().map(|p| &p.1)),
            _ => unreachable!(),
        }
        for d in deltas {
            // The *typed* replay above is mandatory: stock R6 cannot
            // deserialize SourceReceipt. Never treat unknown JSON as proof.
            // Only the #112 build can get here with such a receipt.
            let value = serde_json::to_value(d)?;
            if value["type"] != "source_receipt" {
                continue;
            }
            let receipt = &value["record"];
            let cmd = &receipt["command"];
            let effect = &receipt["effect"];
            let target = &cmd["target"];
            let id: u32 = serde_json::from_value(target["id"].clone())?;
            let save = target["world_id"].as_str().context("world")?;
            ensure!(
                receipt["payload_version"] == 1
                    && world_id.get_or_insert_with(|| save.to_owned()) == save
            );
            let actor: u32 = serde_json::from_value(cmd["actor"].clone())?;
            if !posts.contains_key(&id) {
                continue;
            }
            match cmd["payload"]["kind"].as_str() {
                Some("attribute") => {
                    ensure!(links.insert(id, effect["link"].clone()).is_none());
                }
                Some(op @ ("read" | "decide")) => {
                    if Some(actor) != reader {
                        continue;
                    }
                    let cost = effect["cost_minutes"].as_i64().context("cost")?;
                    // No incomplete delivery, request key or other reader.
                    if t.checked_add(cost).context("time")? > now {
                        continue;
                    }
                    actions.push(
                        json!({"seq":seq,"at":t,"actor":actor,"kind":op,"target":target,
                        "cost":cost,"refs":effect["source_refs"],"opinion":effect["opinion"],
                        "followed":effect["followed"]}),
                    );
                }
                _ => anyhow::bail!("version"),
            }
        }
    }
    ensure!(seqs.len() == posts.len() && actions.len() <= 4096 && archive.len() <= LIMIT);
    // A surviving quotation may point past the R6 retention window.
    // Never send dangling metadata or the reader's references to an
    // unverifiable edition. Do not silently drop negative evidence.
    let mut attributed = BTreeSet::new();
    for link in links.values() {
        for relation in ["parent", "claim"] {
            if let Some(parent) = link["origin"].get(relation) {
                let id: u32 = serde_json::from_value(parent["id"].clone())?;
                ensure!(links.get(&id).is_some_and(|p| p["target"] == *parent));
            }
        }
        attributed.insert(link["attributed_seq"].as_i64().context("attribute")?);
    }
    let mut completed = BTreeSet::new();
    for action in &actions {
        let read = action["kind"] == "read";
        let sources = if read { &attributed } else { &completed };
        for item in action["refs"].as_array().context("refs")? {
            ensure!(sources.contains(&item.as_i64().context("seq")?));
        }
        if read {
            completed.insert(action["seq"].as_i64().context("read")?);
        }
    }
    // Old R6 has no cross-save identifier. Use a new snapshot scope, never
    // infer one from the seed, resident name or file path.
    let scope: String = c.query_row("SELECT lower(hex(randomblob(16)))", [], |r| r.get(0))?;
    let world_id = world_id.unwrap_or_else(|| format!("r6-{scope}"));
    let mut docs = vec![];
    for (id, p) in posts {
        let target = json!({"id":id,"kind":"post","world_id":world_id,"version":1,
            "source_seq":seqs[&id],"author":p.author,"at_minute":p.at.0});
        let link = links.get(&id);
        if let Some(link) = link {
            ensure!(link["target"] == target);
        }
        // Only the native public post window. No implicit account data.
        docs.push(json!({"target":target,"link":link,"text":p.text,"topic":p.topic}));
    }
    let mut out = json!({"format":"knowledgecheck/1","world_id":world_id,"scope":scope,
        "revision":revision,"now":now,"posts":docs});
    if let Some(actor) = reader {
        out["personal"] = json!({"actor":actor,"actions":actions,"archive":archive});
    }
    Ok(out)
}

fn main() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let file = args
        .next()
        .context("knowledgecheck WORLD.db [--owner-reader ID]")?;
    let reader = match args.next() {
        None => None,
        Some(flag) => {
            ensure!(flag == "--owner-reader", "ожидается --owner-reader ID");
            Some(
                args.next()
                    .and_then(|id| id.to_str()?.parse().ok())
                    .context("ID")?,
            )
        }
    };
    ensure!(args.next().is_none());
    let snapshot = snapshot(Path::new(&file), reader).map_err(snapshot_diagnostic)?;
    let bytes = serde_json::to_vec(&snapshot)?;
    ensure!(bytes.len() <= 4 * 1024 * 1024, "Слишком большой снимок");
    std::io::Write::write_all(&mut std::io::stdout().lock(), &bytes)?;
    Ok(())
}
