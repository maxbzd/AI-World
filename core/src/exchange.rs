//! The exchange: every company in the world, from the ones that exist at the start to those the
//! residents found, is listed with a ticker and a share price. Prices are set by code from the
//! company's value each month end (an `Event::Quotes`), so history replays exactly.

use crate::model::BusinessId;
use crate::stats::valuation_uah;
use crate::time::SimTime;
use crate::world::{Business, World};
use serde_json::{Value, json};
use std::collections::BTreeMap;

/// Every company has this many shares; the owner and investors hold them by their stakes.
pub const SHARES: f64 = 10_000.0;

/// Price of one share in kopiykas.
pub fn price_minor(b: &Business) -> i64 {
    ((valuation_uah(b) * 100.0) / SHARES).round().max(1.0) as i64
}

fn letters(name: &str) -> String {
    let words: Vec<&str> = name.split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).collect();
    let s: String = if words.len() >= 2 {
        words.iter().take(4).filter_map(|w| w.chars().next()).collect()
    } else {
        let w = words.first().copied().unwrap_or("CO");
        let mut out = String::new();
        for (i, c) in w.chars().enumerate() {
            if i == 0 || !"aeiouAEIOUаеёиоуыэюя".contains(c) {
                out.push(c);
            }
            if out.chars().count() >= 4 {
                break;
            }
        }
        out
    };
    let s: String = s.to_uppercase().chars().filter(|c| c.is_alphanumeric()).collect();
    if s.chars().count() < 2 { format!("{s}X") } else { s }
}

/// Unique tickers for every company, stable across calls (by company number).
pub fn tickers(world: &World) -> BTreeMap<BusinessId, String> {
    let mut used: BTreeMap<String, u32> = BTreeMap::new();
    let mut out = BTreeMap::new();
    for b in world.businesses.values() {
        let base = letters(&b.name);
        let n = used.entry(base.clone()).or_insert(0);
        *n += 1;
        out.insert(b.id, if *n == 1 { base } else { format!("{base}{n}") });
    }
    out
}

fn r2(x: f64) -> f64 {
    (x * 100.0).round() / 100.0
}

/// History of one company: (date, price in UAH).
fn history(quotes: &[(SimTime, Vec<(u32, i64)>)], id: BusinessId) -> Vec<(SimTime, f64)> {
    quotes.iter().filter_map(|(t, p)| p.iter().find(|(b, _)| *b == id).map(|(_, m)| (*t, *m as f64 / 100.0))).collect()
}

/// A company joins the index after this many month-end quotes, so a newborn shop whose price
/// leaps from its start-up cash to its first real profit does not move the market.
const SEASONING: usize = 3;

/// Index change of one month: value-weighted over the seasoned companies quoted in both months,
/// each one's move limited to a halving or a doubling.
pub fn index_change(quotes: &[(SimTime, Vec<(u32, i64)>)], i: usize) -> Option<f64> {
    if i == 0 {
        return None;
    }
    let prev: BTreeMap<u32, i64> = quotes[i - 1].1.iter().copied().collect();
    let (mut before, mut after) = (0.0, 0.0);
    for (b, p) in &quotes[i].1 {
        let seasoned = quotes[..i].iter().filter(|(_, ps)| ps.iter().any(|(x, _)| x == b)).count() >= SEASONING;
        let Some(q) = prev.get(b).filter(|x| **x > 0 && seasoned) else { continue };
        let w = *q as f64;
        before += w;
        after += w * (*p as f64 / w).clamp(0.5, 2.0);
    }
    if before > 0.0 { Some(after / before - 1.0) } else { None }
}

/// Index series, base 1000, chained month to month.
fn index_series(quotes: &[(SimTime, Vec<(u32, i64)>)]) -> Vec<(String, f64)> {
    let mut out = vec![];
    let mut level = 1000.0;
    for (i, (t, _)) in quotes.iter().enumerate() {
        if let Some(ch) = index_change(quotes, i) {
            level *= 1.0 + ch;
        }
        out.push((t.date_string(), r2(level)));
    }
    out
}

pub fn exchange(world: &World, quotes: &[(SimTime, Vec<(u32, i64)>)], limit_history: usize) -> Value {
    let tk = tickers(world);
    let mut rows: Vec<Value> = vec![];
    let mut total_cap = 0.0;
    let mut open_n = 0;
    for b in world.businesses.values() {
        let h = history(quotes, b.id);
        let price = if b.open { price_minor(b) as f64 / 100.0 } else { h.last().map(|x| x.1).unwrap_or(0.0) };
        let prev = if h.len() >= 2 { Some(h[h.len() - 2].1) } else { h.first().map(|x| x.1) };
        let first = h.first().map(|x| x.1).unwrap_or(price);
        let change_1m = prev.filter(|p| *p > 0.0).map(|p| price / p - 1.0).unwrap_or(0.0);
        let since = if first > 0.0 { price / first - 1.0 } else { 0.0 };
        let cap = if b.open { price * SHARES } else { 0.0 };
        if b.open {
            total_cap += cap;
            open_n += 1;
        }
        let spark: Vec<f64> = h.iter().rev().take(limit_history).rev().map(|x| x.1).collect();
        rows.push(json!({
            "id": b.id, "ticker": tk[&b.id], "name": b.name, "archetype": b.archetype, "archetype_ru": crate::i18n::archetype_ru(&b.archetype), "city": b.city, "owner": b.owner,
            "status": if b.open { "open" } else { "delisted" }, "price": r2(price), "change_1m": r2(change_1m * 100.0), "change_total": r2(since * 100.0),
            "market_cap": r2(cap), "shares": SHARES, "revenue_month": b.revenue_last as f64 / 100.0, "profit_month": b.profit_last as f64 / 100.0,
            "pe": if b.profit_last > 0 { Some(r2(cap / (b.profit_last as f64 / 100.0 * 12.0))) } else { None::<f64> },
            "listed": b.founded.date_string(), "delisted": b.closed.map(|t| t.date_string()), "spark": spark, "employees": b.employees.len(),
        }));
    }
    let mut movers: Vec<&Value> = rows.iter().filter(|r| r["status"] == "open").collect();
    movers.sort_by(|a, b| b["change_1m"].as_f64().partial_cmp(&a["change_1m"].as_f64()).unwrap());
    let gainers: Vec<Value> = movers.iter().take(5).map(|v| (*v).clone()).collect();
    let losers: Vec<Value> = movers.iter().rev().take(5).map(|v| (*v).clone()).collect();
    let idx = index_series(quotes);
    let idx_change = if idx.len() >= 2 { r2((idx[idx.len() - 1].1 / idx[idx.len() - 2].1 - 1.0) * 100.0) } else { 0.0 };
    json!({
        "date": world.now.date_string(),
        "index": {"name": "AIW-Index", "level": idx.last().map(|x| x.1).unwrap_or(1000.0), "change_1m": idx_change, "series": idx},
        "market": {"listed": open_n, "delisted": world.businesses.len() - open_n as usize, "market_cap": r2(total_cap)},
        "companies": rows, "gainers": gainers, "losers": losers,
    })
}

pub fn company(world: &World, quotes: &[(SimTime, Vec<(u32, i64)>)], id: BusinessId) -> Option<Value> {
    let b = world.businesses.get(&id)?;
    let tk = tickers(world);
    let h = history(quotes, id);
    let name = |r: u32| world.residents.get(&r).map(|x| x.name.clone()).unwrap_or_default();
    let price = if b.open { price_minor(b) as f64 / 100.0 } else { h.last().map(|x| x.1).unwrap_or(0.0) };
    let owner_pct = b.owner_share() as f64 * 100.0;
    let mut holders: Vec<Value> = vec![json!({"id": b.owner, "name": name(b.owner), "pct": r2(owner_pct), "role": "основатель", "value": r2(price * SHARES * owner_pct / 100.0)})];
    if b.float_pct > 0.0 {
        holders.push(json!({"id": 0, "name": "Свободное обращение (публика)", "pct": r2(b.float_pct as f64 * 100.0), "role": "публика", "value": r2(price * SHARES * b.float_pct as f64)}));
    }
    holders.extend(b.stakes.iter().map(|(r, s)| json!({"id": r, "name": name(*r), "pct": r2(*s as f64 * 100.0), "role": "инвестор", "value": r2(price * SHARES * *s as f64)})));
    Some(json!({
        "id": b.id, "ticker": tk[&b.id], "name": b.name, "archetype": b.archetype, "archetype_ru": crate::i18n::archetype_ru(&b.archetype), "pitch": b.pitch, "city": b.city, "district": b.district,
        "owner": {"id": b.owner, "name": name(b.owner)}, "open": b.open, "founded": b.founded.date_string(), "closed": b.closed.map(|t| t.date_string()),
        "price": r2(price), "shares": SHARES, "market_cap": r2(if b.open { price * SHARES } else { 0.0 }),
        "cash": b.cash_minor as f64 / 100.0, "revenue_month": b.revenue_last as f64 / 100.0, "profit_month": b.profit_last as f64 / 100.0,
        "reputation": b.reputation, "fit": b.fit, "months_loss": b.months_loss,
        "employees": b.employees.keys().map(|r| json!({"id": r, "name": name(*r)})).collect::<Vec<_>>(),
        "target_staff": b.target_staff, "holders": holders,
        "seeking_funding": b.funding_ask.map(|(a, e)| json!({"amount": a as f64 / 100.0, "equity_pct": e * 100.0})),
        "products": b.products.iter().map(|p| json!({"name": p.name, "category": p.category, "price": p.price_minor as f64 / 100.0, "quality": p.quality})).collect::<Vec<_>>(),
        "history": h.iter().map(|(t, p)| json!({"date": t.date_string(), "price": r2(*p)})).collect::<Vec<_>>(),
    }))
}
