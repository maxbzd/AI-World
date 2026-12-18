//! Offline owner transaction. Principal is supplied by the host separately from JSON.
use super::*;
use crate::{
    events::Event,
    pack::Pack,
    replay::SavedReplay,
    rng::{fnv1a, mix},
};
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use serde_json::{Value, json};
use std::path::Path;
fn read(c: &Connection, pack: &Pack) -> Result<(World, i64, String)> {
    ensure!(
        !c.query_row(
            "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
            [],
            |r| r.get::<_, bool>(0)
        )?,
        "Мир ещё не запущен"
    );
    let mut rep = SavedReplay::read(c)?;
    rep.track_catalog_snapshot();
    let mut w = World::default();
    let mut rev = 0;
    let mut st = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rs = st.query([])?;
    while let Some(row) = rs.next()? {
        rev = row.get(0)?;
        let ev: Event = serde_json::from_str(row.get_ref(4)?.as_str()?)?;
        if let Event::WorldCreated { pack_hash, .. } = &ev {
            ensure!(*pack_hash == pack.hash, "Другой пакет мира");
        }
        ensure!(
            row.get_ref(2)?.as_str()? == ev.kind() && row.get::<_, Option<u32>>(3)? == ev.subject(),
            "Повреждён заголовок события {rev}"
        );
        rep.apply(&mut w, rev, SimTime(row.get(1)?), &ev)?;
    }
    let snapshot = rep.catalog_snapshot().context("Нет снимка")?;
    rep.finish(&mut w)?;
    Ok((w, rev, snapshot))
}
fn scope(path: &Path, w: &World) -> Result<String> {
    let p = path.canonicalize()?;
    let m = p.metadata()?;
    let birth = m
        .created()?
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    let mut id = mix(
        fnv1a(p.as_os_str().as_encoded_bytes()),
        mix(w.seed, mix(birth as u64, (birth >> 64) as u64)),
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        id = mix(id, mix(m.dev(), m.ino()));
    }
    Ok(format!("{id:016x}"))
}
pub fn view(path: &Path, pack: &Pack, product: Product, principal: Option<u32>) -> Result<Value> {
    let mut c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    let (w, revision, snapshot) = read(&tx, pack)?;
    let title = w
        .residents
        .get(&product.owner)
        .filter(|r| r.alive && !r.real)
        .and_then(|r| {
            r.works.iter().find(|b| {
                b.id == product.work
                    && crate::works::kind(&b.kind).is_some_and(|k| k.id == "app")
                    && b.published.is_some_and(|t| t <= w.now)
            })
        })
        .map(|work| &work.title);
    let shop = w.appstores.shops.get(&product).filter(|_| title.is_some());
    let public=shop.map(|s|json!({"website":true,"price_minor":s.price,"known_unique_users":s.readers.len(),"listings":s.listings.iter().map(|(channel,version)|json!({"channel":channel,"version":version,"requirements":s.builds[version]})).collect::<Vec<_>>() }));
    let mine=principal.map(|id|->Result<Value>{let a=person(&w,id)?;let own=w.appstores.shops.get(&product);let cl=own.and_then(|s|s.clients.get(&id));Ok(json!({"resident":id,"balance_minor":a.cash_minor,"device":w.appstores.devices.get(&id),"licensed":own.is_some_and(|s|s.licenses.contains(&id)),"client":cl,"publisher_available":title.is_some(),"recalled":own.zip(cl).is_some_and(|(s,cl)|s.recalled.contains(&cl.version)),"last_reminder_minute":own.and_then(|s|s.reminders.get(&id))}))}).transpose()?;
    Ok(
        json!({"simulation":true,"catalogs":{"app_store":"App Store","google_play":"Google Play","independent":"Независимый каталог"},"world_id":scope(path,&w)?,"snapshot":snapshot,"now":w.now.0,"revision":revision,"product":product,"title":title,"shop":public,"mine":mine}),
    )
}
/// Resolve a historical release even after it has disappeared from every shelf.
pub fn edition(path: &Path, pack: &Pack, p: Product, version: u16) -> Result<Value> {
    let mut c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let tx = c.transaction()?;
    let (w, revision, snapshot) = read(&tx, pack)?;
    let s = w
        .appstores
        .shops
        .get(&p)
        .context("Нет доступного выпуска")?;
    let b = s.builds.get(&version).context("Нет доступного выпуска")?;
    Ok(
        json!({"simulation":true,"world_id":scope(path,&w)?,"snapshot":snapshot,"revision":revision,"product":p,"version":version,
      "requirements":b,"released_seq":s.published_seq[&version],"recalled_seq":s.recalled_seq.get(&version),
      "listed_in":s.listings.iter().filter(|(_,v)|*v==version).map(|(ch,_)|ch).collect::<Vec<_>>() }),
    )
}
pub fn act(path: &Path, pack: &Pack, principal: u32, r: Request, confirm: bool) -> Result<Value> {
    ensure!(r.actor == principal, "Другой исполнитель");
    let mut c = Connection::open_with_flags(
        path,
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
    let (w, rev, snapshot) = read(&tx, pack)?;
    ensure!(scope(path, &w)? == r.world_id, "Другой файл или мир");
    if let Some(old) = w
        .appstores
        .receipts
        .get(&(r.world_id.clone(), r.request_id.clone()))
    {
        ensure!(old.request == r, "Ключ занят другой командой");
        return Ok(
            json!({"accepted":true,"reason":"replayed","event_ref":r.revision+1,"paid_minor":old.paid_minor,"new_charge_minor":0,"revision":rev}),
        );
    }
    ensure!(
        r.snapshot.as_deref() == Some(snapshot.as_str()),
        "Состояние восстановлено из другого продолжения"
    );
    let cost = if confirm {
        Catalog::check(&w, &r, rev, w.now)?
    } else {
        Catalog::quote(&w, &r, rev, w.now)?
    };
    if !confirm {
        return Ok(
            json!({"accepted":false,"reason":"preview","paid_minor":0,"quoted_minor":cost,"revision":rev}),
        );
    }
    // The web address and the installed client resolve the same edition of
    // the SAME page. Listing/preview/retry do not expose its contents.
    let page = if matches!(r.intent, Intent::OpenWeb {} | Intent::OpenClient {}) {
        let work = w.residents[&r.product.owner]
            .works
            .iter()
            .find(|v| v.id == r.product.work)
            .context("Нет страницы")?;
        let shop = &w.appstores.shops[&r.product];
        Some(
            json!({"route":format!("r6:work/{}/{}",r.product.owner,r.product.work),
            "title":work.title,"note":shop.note.as_ref().map(|(_,s)|s),"source_seq":shop.note.as_ref().map(|(seq,_)|seq)}),
        )
    } else {
        None
    };
    let rec = Record {
        request: r,
        paid_minor: cost,
    };
    let seal = w.appstores.next_seal(w.now, &rec);
    let ev = Event::AppstoresV1 {
        record: Box::new(rec),
    };
    tx.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,?3,?4)",
        params![
            w.now.0,
            ev.kind(),
            ev.subject(),
            serde_json::to_string(&ev)?
        ],
    )?;
    ensure!(
        tx.last_insert_rowid() == rev + 1,
        "Граница журнала изменилась"
    );
    tx.execute(
        "INSERT OR REPLACE INTO meta(key,value) VALUES (?1,?2)",
        params![SEAL, seal.to_string()],
    )?;
    tx.commit()?;
    Ok(
        json!({"accepted":true,"reason":"committed","event_ref":rev+1,"paid_minor":cost,"new_charge_minor":cost,"revision":rev+1,"page":page}),
    )
}
