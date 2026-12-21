//! Inside appstores::desk when staged on exact #149: use its real replay and commit.
//! Never copy licence or debit logic. Public reports contain no private page or identified users.
use super::{Intent, Product, Request, act, read, scope};
use crate::{
    growth::{self, Context, DAY, Mode, Offer, Opening},
    pack::Pack,
};
use anyhow::{Context as _, Result, ensure};
use rusqlite::{Connection, OpenFlags};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

fn db(path: &Path) -> Result<Connection> {
    Ok(Connection::open_with_flags(
        path,
        OpenFlags::SQLITE_OPEN_READ_ONLY,
    )?)
}
fn visit(i: &Intent) -> bool {
    matches!(i, Intent::OpenWeb {} | Intent::OpenClient {})
}
pub fn plan(path: &Path, p: &Pack, actor: u32, cap: i64, m: Mode) -> Result<Value> {
    ensure!((0..=100_000_000).contains(&cap), "Лимит вне диапазона");
    let mut c = db(path)?;
    let tx = c.transaction()?;
    let (w, rev, snap) = read(&tx, p)?;
    let now = w.now.0;
    let me = w
        .residents
        .get(&actor)
        .filter(|r| !r.real && crate::life::available(r, w.now))
        .context("Недоступен вымышленный житель")?;
    let scope = scope(path, &w)?;
    let h: Vec<_> = w
        .appstores
        .receipts
        .values()
        .filter(|v| v.request.actor == actor && visit(&v.request.intent) && v.request.now <= now)
        .map(|v| Opening {
            minute: v.request.now,
            // #149 verifies request.revision == event seq - 1 in SavedReplay and
            // in the native write transaction. No ordering by request/map key.
            receipt_seq: v.request.revision + 1,
            product: (v.request.product.owner, v.request.product.work),
        })
        .collect();
    let mut offers = vec![];
    for (k, s) in &w.appstores.shops {
        let Some(owner) = w.residents.get(&k.owner).filter(|a| a.alive && !a.real) else {
            continue;
        };
        let mut works = owner.works.iter().filter(|x| x.id == k.work);
        let Some(x) = works.next().filter(|x| {
            x.quality.is_finite()
                && (0.0..=100.0).contains(&x.quality)
                && crate::works::kind(&x.kind).is_some_and(|k| k.id == "app")
                && x.published.is_some_and(|t| t <= w.now)
        }) else {
            continue;
        };
        if works.next().is_some() {
            continue;
        }
        let colleague = me.employer.is_some_and(|id| {
            w.businesses.get(&id).is_some_and(|b| {
                b.open
                    && b.employees.contains_key(&me.id)
                    && (b.owner == owner.id
                        || (owner.employer == Some(id) && b.employees.contains_key(&owner.id)))
            })
        });
        let due = if s.licenses.contains(&actor) {
            0
        } else {
            s.price
        };
        // A projected shop is not proof of entitlement. Check upstream rights on EVERY
        // candidate before ranking, so a denied high score cannot hide a permitted one.
        let check = Request {
            actor,
            product: *k,
            request_id: format!("growth151-{actor}-{}", now.div_euclid(DAY)),
            approved_minor: due,
            world_id: scope.clone(),
            snapshot: Some(snap.clone()),
            revision: rev,
            now,
            intent: Intent::OpenWeb {},
        };
        if super::Catalog::check(&w, &check, rev, w.now).is_err() {
            continue;
        }
        offers.push(Offer {
            key: (k.owner, k.work),
            audience: s.readers.len(),
            colleague,
            quality: x.quality.round() as u8,
            due,
            local: me.city == owner.city,
        });
    }
    let ctx = Context {
        actor,
        seed: w.seed,
        now,
        cash: me.cash_minor,
        cap,
        local_interest: ((1. - me.traits.openness.clamp(0., 1.)) * 100.).round() as u8,
        openness: (me.traits.openness.clamp(0., 1.) * 100.).round() as u8,
    };
    let Some((key, f, outside)) = growth::choose(ctx, &offers, &h, m) else {
        return Ok(
            json!({"status":"outside_or_already_active","world_id":scope,"snapshot":snap,"now":now,"ticket":null,"eligible_offers":offers.len()}),
        );
    };
    let product = Product {
        owner: key.0,
        work: key.1,
    };
    let due = offers.iter().find(|o| o.key == key).unwrap().due;
    let q = Request {
        actor,
        product,
        request_id: format!("growth151-{actor}-{}", now.div_euclid(DAY)),
        approved_minor: due,
        world_id: scope,
        snapshot: Some(snap),
        revision: rev,
        now,
        intent: Intent::OpenWeb {},
    };
    super::Catalog::check(&w, &q, rev, w.now)?;
    Ok(
        json!({"status":"proposed","ticket":q,"factors":{"usefulness":f.value,"colleagues":f.colleagues,"habit":f.habit,"audience":f.audience,"price_penalty":f.price,"switching_penalty":f.switching,"occasion":f.occasion,"score":f.total(),"outside":outside}}),
    )
}
pub fn apply(path: &Path, p: &Pack, actor: u32, cap: i64, m: Mode, q: Request) -> Result<Value> {
    ensure!(
        std::env::var("AIWORLD_GROWTH").as_deref() == Ok("1")
            && std::env::var("AIWORLD_APPSTORES").as_deref() == Ok("1"),
        "Эксперимент выключен"
    );
    ensure!(
        actor == q.actor
            && (0..=100_000_000).contains(&cap)
            && (0..=cap).contains(&q.approved_minor)
            && matches!(q.intent, Intent::OpenWeb {})
            && q.request_id == format!("growth151-{actor}-{}", q.now.div_euclid(DAY)),
        "Неподходящее намерение"
    );
    // A replay may acknowledge an old, already-settled action, but must not return old page data.
    {
        let mut c = db(path)?;
        let tx = c.transaction()?;
        let (w, _, _) = read(&tx, p)?;
        ensure!(scope(path, &w)? == q.world_id, "Другой файл мира");
        if let Some(old) = w
            .appstores
            .receipts
            .get(&(q.world_id.clone(), q.request_id.clone()))
        {
            ensure!(old.request == q, "Ключ уже занят");
            return Ok(
                json!({"status":"already_committed","event":q.revision+1,"new_charge_minor":0}),
            );
        }
    }
    let proposed = plan(path, p, actor, cap, m)?;
    ensure!(
        proposed["ticket"] == serde_json::to_value(&q)?,
        "Устаревший или подменённый выбор"
    );
    let out = act(path, p, actor, q, true)?;
    Ok(
        json!({"status":out["reason"],"event":out["event_ref"],"new_charge_minor":out["new_charge_minor"]}),
    )
}
pub fn summary(path: &Path, p: &Pack) -> Result<Value> {
    let mut c = db(path)?;
    let tx = c.transaction()?;
    let (w, rev, snap) = read(&tx, p)?;
    let t = w.now.0;
    let mut active: BTreeMap<u32, BTreeSet<(u32, u32)>> = BTreeMap::new();
    let mut products = vec![];
    // Group actual receipts once; enumerating the entire history per product would scale quadratically.
    let mut histories = BTreeMap::<Product, BTreeMap<u32, Vec<i64>>>::new();
    let mut totals = BTreeMap::<Product, i64>::new();
    for record in w.appstores.receipts.values().filter(|r| r.request.now <= t) {
        let q = &record.request;
        let paid = totals.entry(q.product).or_default();
        *paid = paid
            .checked_add(record.paid_minor)
            .context("Слишком большая сумма")?;
        if visit(&q.intent) {
            histories
                .entry(q.product)
                .or_default()
                .entry(q.actor)
                .or_default()
                .push(q.now);
        }
    }
    for k in w.appstores.shops.keys() {
        let mut hist = histories.remove(k).unwrap_or_default();
        let paid = totals.get(k).copied().unwrap_or(0);
        let (mut recent, mut churn, mut delayed, mut back_gap, mut opens) = (0, 0, 0, 0, 0);
        for (id, m) in &mut hist {
            m.sort_unstable();
            opens += m.len();
            let in30 = m.iter().any(|a| *a > t - 30 * DAY);
            let prev = m.iter().any(|a| *a > t - 60 * DAY && *a <= t - 30 * DAY);
            if in30 {
                recent += 1;
                active.entry(*id).or_default().insert((k.owner, k.work));
            }
            if prev && !in30 {
                churn += 1;
            }
            if m.last().unwrap() - m[0] >= 30 * DAY {
                delayed += 1;
            }
            if m.windows(2).any(|v| v[1] - v[0] >= 30 * DAY) {
                back_gap += 1;
            }
        }
        products.push(json!({"owner":k.owner,"work":k.work,"opens":opens,"reach":hist.len(),"active_30d":recent,"churn_30d":churn,"first_to_return_30d":delayed,"returned_after_gap_30d":back_gap,"paid_minor_all_catalog_operations":paid}));
    }
    Ok(
        json!({"simulation":true,"world_id":scope(path,&w)?,"revision":rev,"snapshot":snap,"at":t,"products":products,"multi_active_30d":active.values().filter(|s|s.len()>1).count(),"unique_active_30d":active.len()}),
    )
}

/// Explicitly enabled operator cadence, no named residents or products prescribed.
/// Run after a normal R6 step. Bind the window to the reviewed world and R6 time.
/// Retrying after a partial process failure skips actors with completed opens.
pub fn window(
    path: &Path,
    p: &Pack,
    scope_id: &str,
    snapshot: &str,
    at: i64,
    cap: i64,
    m: Mode,
) -> Result<Value> {
    ensure!(
        std::env::var("AIWORLD_GROWTH").as_deref() == Ok("1")
            && std::env::var("AIWORLD_APPSTORES").as_deref() == Ok("1"),
        "Эксперимент выключен"
    );
    ensure!((0..=100_000_000).contains(&cap), "Лимит вне диапазона");
    let actors = {
        let mut c = db(path)?;
        let tx = c.transaction()?;
        let (w, _, snap) = read(&tx, p)?;
        ensure!(
            scope(path, &w)? == scope_id && w.now.0 == at && snap == snapshot,
            "Другой мир или время"
        );
        w.residents
            .values()
            .filter(|r| !r.real && crate::life::available(r, w.now))
            .map(|r| r.id)
            .collect::<Vec<_>>()
    };
    let (mut used, mut outside, mut paid) = (0, 0, 0i64);
    let mut expected_snap = snapshot.to_string();
    for actor in actors {
        let plan = plan(path, p, actor, cap, m)?;
        if plan["ticket"].is_null() {
            ensure!(
                plan["world_id"] == scope_id
                    && plan["now"] == at
                    && plan["snapshot"] == expected_snap,
                "Непредвиденное изменение между решениями"
            );
            outside += 1;
            continue;
        }
        let q: Request = serde_json::from_value(plan["ticket"].clone())?;
        ensure!(
            q.world_id == scope_id
                && q.now == at
                && q.snapshot.as_deref() == Some(expected_snap.as_str()),
            "Смена мира или времени: окно остановлено"
        );
        // Derive only the snapshot of our own anticipated native receipt, never trust a
        // freshly reopened file as the allowed successor to the reviewed continuation.
        let ev = crate::events::Event::AppstoresV1 {
            record: Box::new(super::Record {
                paid_minor: q.approved_minor,
                request: q.clone(),
            }),
        };
        let next = crate::appstores::advance_snapshot(
            u64::from_str_radix(&expected_snap, 16)?,
            q.revision + 1,
            crate::time::SimTime(at),
            &ev,
        )?;
        let result = apply(path, p, actor, cap, m, q)?;
        expected_snap = format!("{next:016x}");
        if result["status"] == "committed" {
            used += 1;
            paid = paid
                .checked_add(result["new_charge_minor"].as_i64().context("Нет суммы")?)
                .context("Слишком большая сумма")?;
        }
    }
    let after = summary(path, p)?;
    ensure!(
        after["world_id"] == scope_id && after["at"] == at && after["snapshot"] == expected_snap,
        "Мир изменился"
    );
    Ok(
        json!({"snapshot":after["snapshot"],"revision":after["revision"],"status":"completed_window","opens":used,"declined_or_already_active":outside,"new_charge_minor":paid}),
    )
}
