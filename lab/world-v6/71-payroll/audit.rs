//! Independent observer: don't read Book to discover contract changes.
use aiworld_core::{business, events::Event, model::Delta, rng::Rng, sim::Sim, world::World};
use anyhow::{Result, ensure};
use rusqlite::{Connection, OpenFlags};
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path};

fn cause(e: &Event, person: u32) -> &str {
    let relevant = |(id, d): &(u32, Delta)| {
        if *id != person {
            return None;
        }
        match d {
            Delta::Employ { .. } => Some("hire"),
            Delta::Quit => Some("quit"),
            Delta::Raise { .. } => Some("rate"),
            Delta::MoveCity { .. } => Some("city"),
            Delta::SetJob { .. } => Some("external"),
            Delta::ResumeTrade { .. } => Some("return"),
            _ => None,
        }
    };
    match e {
        Event::ActionResolved { actions, .. } => actions
            .iter()
            .flat_map(|a| &a.effects)
            .filter_map(relevant)
            .next_back(),
        Event::Effects { effects, .. } => effects.iter().filter_map(relevant).next_back(),
        _ => None,
    }
    .unwrap_or_else(|| e.kind())
}

fn metadata(db: &Path) -> Result<BTreeMap<i64, Value>> {
    let c = Connection::open_with_flags(db, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut q =
        c.prepare("SELECT seq,payload FROM events WHERE kind IN ('payday','business_monthly')")?;
    let mut rows = q.query([])?;
    let mut map = BTreeMap::new();
    while let Some(r) = rows.next()? {
        let mut event: Value = serde_json::from_str(r.get_ref(1)?.as_str()?)?;
        map.insert(r.get(0)?, event["payroll71"].take());
    }
    Ok(map)
}

pub fn run(s: &Sim, db: &Path) -> Result<Value> {
    let mut tags = metadata(db)?;
    let mut w = World::default();
    let mut current = BTreeMap::new();
    let mut changes = vec![];
    let mut posts = vec![];
    let mut companies = BTreeMap::new();
    let mut cumulative = BTreeMap::new();
    let mut events = 0i64;
    let ratio = s.pack.world.demographics.net_wage_ratio;
    let mut extras = vec![];
    for (t, e) in s.store.load_events()? {
        events += 1;
        let seq = events;
        let mut amounts = BTreeMap::<u32, (i64, i64, Option<i64>, i64)>::new();
        let mut till = None;
        let mut payer = None;
        let mut firm = Value::Null;
        let mut posted = false;
        let price = s.pack.inflation_at(t);
        let tag = tags.remove(&seq).unwrap_or(Value::Null);
        match &e {
            Event::Payday { id, amount_minor } => {
                let r = &w.residents[id];
                ensure!(r.alive && t.ymd().2 == 5 && t.minute_of_day() == 480);
                amounts.insert(
                    *id,
                    (r.cash_minor, r.life.earned_wages, Some(*amount_minor), 0),
                );
                posted = true;
            }
            Event::BusinessMonthly {
                id,
                revenue_minor,
                costs_minor,
                profit_minor,
                wages,
                dividends,
                ..
            } => {
                w.now = t;
                let b = &w.businesses[id];
                ensure!(b.open && t.ymd().2 == 1 && t.minute_of_day() == 0);
                let mut rng = Rng::keyed(w.seed, &[0xB125, u64::from(*id), t.0 as u64]);
                let m = if tag.is_null() {
                    business::month(&s.pack, &w, b, t, &mut rng)
                } else {
                    #[cfg(feature = "period71")]
                    {
                        let sheet = tag["lines"]
                            .as_array()
                            .unwrap()
                            .iter()
                            .map(|l| {
                                (
                                    l["id"].as_u64().unwrap() as u32,
                                    l["gross"].as_i64().unwrap(),
                                    l["net"].as_i64().unwrap(),
                                )
                            })
                            .collect::<Vec<_>>();
                        business::month_with_sheet(&s.pack, &w, b, t, &mut rng, Some(&sheet))
                    }
                    #[cfg(not(feature = "period71"))]
                    {
                        anyhow::bail!("use the lab probe to audit marked statements")
                    }
                };
                ensure!(
                    (
                        m.revenue_minor,
                        m.costs_minor,
                        m.profit_minor,
                        &m.wages,
                        &m.dividends
                    ) == (
                        *revenue_minor,
                        *costs_minor,
                        *profit_minor,
                        wages,
                        dividends
                    ),
                    "repricing #{seq}"
                );
                for &(rid, net) in wages {
                    let r = &w.residents[&rid];
                    ensure!(
                        r.alive
                            && amounts
                                .insert(rid, (r.cash_minor, r.life.earned_wages, Some(net), 0))
                                .is_none()
                    );
                }
                for &(rid, div) in dividends {
                    let r = &w.residents[&rid];
                    amounts
                        .entry(rid)
                        .or_insert((r.cash_minor, r.life.earned_wages, None, 0))
                        .3 += div;
                }
                let div = dividends.iter().map(|(_, amount)| *amount).sum::<i64>();
                till = Some((*id, b.cash_minor + profit_minor - div - b.sales_month));
                firm = json!({"before":b.cash_minor,"sales":b.sales_month,"profit":profit_minor,"costs":costs_minor,
                    "dividends":div,"revenue":revenue_minor,"name":b.name,"staff":b.employees.len()});
                payer = Some(*id);
                posted = true;
            }
            Event::ActionResolved { id, actions, .. } => {
                for a in actions {
                    if a.ok
                        && matches!(
                            &a.primitive,
                            aiworld_core::model::Primitive::SpendTime {
                                activity: aiworld_core::model::Activity::WorkExtra,
                                ..
                            }
                        )
                    {
                        let net = a
                            .effects
                            .iter()
                            .filter_map(|(who, d)| match d {
                                Delta::Cash { amount } if who == id => Some(*amount),
                                _ => None,
                            })
                            .sum::<i64>();
                        extras
                            .push(json!({"kind":"work_extra","id":id,"seq":seq,"net":net,"at":t}));
                    }
                }
            }
            Event::Effects { id, cause, effects } if cause == "stipend" => {
                for (rid, d) in effects {
                    if let Delta::Cash { amount } = d {
                        ensure!(rid == id);
                        extras
                            .push(json!({"kind":"stipend","id":id,"seq":seq,"net":amount,"at":t}));
                    }
                }
            }
            _ => {}
        }
        if posted && tag.is_null() {
            for (id, (_, _, net, _)) in &amounts {
                if let Some(v) = net {
                    let r = &w.residents[id];
                    ensure!(
                        r.employer == payer
                            && *v == (r.wage_minor as f64 * price * ratio).round() as i64
                    );
                }
            }
        }
        w.apply(t, &e);
        if let Some((id, after)) = till {
            ensure!(w.businesses[&id].cash_minor == after, "till #{seq}");
            firm["after"] = json!(w.businesses[&id].cash_minor);
        }
        if posted {
            let mut rows = vec![];
            for (id, (before, earned, net, div)) in amounts {
                let r = &w.residents[&id];
                let amount = net.unwrap_or_default();
                ensure!(
                    amount >= 0
                        && r.cash_minor == before + amount + div
                        && r.life.earned_wages == earned + amount,
                    "wallet #{seq}/{id}"
                );
                *cumulative.entry(id).or_insert(0i64) += amount;
                rows.push(
                    json!({"id":id,"before":before,"net":net,"div":div,"after":r.cash_minor,
                    "earned_before":earned,"earned_after":r.life.earned_wages}),
                );
            }
            posts.push(json!({"seq":seq,"at":t,"payer":payer,"rows":rows,"firm":firm,"tag":tag}));
        }
        for r in w.residents.values() {
            let state = (
                r.employer,
                r.wage_minor,
                r.alive,
                r.job_since,
                r.profession.clone(),
                r.city.clone(),
            );
            if current.get(&r.id) != Some(&state) {
                if let Some(id) = r.employer {
                    let b = &w.businesses[&id];
                    ensure!(
                        b.open && b.employees.get(&r.id) == Some(&r.wage_minor),
                        "contract #{seq}"
                    );
                }
                current.insert(r.id, state);
                changes.push(json!({"seq":seq,"at":t,"id":r.id,"payer":r.employer,"rate":r.wage_minor,
                    "since":r.job_since,"alive":r.alive,"city":r.city,"title":r.profession,"why":cause(&e,r.id)}));
            }
        }
        for (&id, b) in &w.businesses {
            let info = companies
                .entry(id)
                .or_insert_with(|| json!({"id":id,"seq":seq,"at":t,"closed":null,"name":b.name}));
            if !b.open && info["closed"].is_null() {
                info["closed"] = json!([seq, t]);
            }
        }
    }
    ensure!(
        tags.is_empty() && w.digest() == s.world.digest(),
        "incomplete replay"
    );
    for (&id, r) in &w.residents {
        ensure!(
            r.life.earned_wages == cumulative.get(&id).copied().unwrap_or(0),
            "earnings {id}"
        );
    }
    let mut prices = BTreeMap::new();
    for (day, minute) in [(1, 0), (5, 480)] {
        let mut t = w.start.next_monthly(day, minute);
        while t <= s.world.now {
            prices.insert(t.0, s.pack.inflation_at(t));
            t = t.next_monthly(day, minute);
        }
    }
    let cash = w.residents.values().map(|r| r.cash_minor).sum::<i64>();
    let firms = w.businesses.values().map(|b| b.cash_minor).sum::<i64>();
    let negative = w
        .residents
        .values()
        .filter(|r| r.alive && r.cash_minor < 0)
        .count();
    Ok(
        json!({"state":super::stamp(s),"seed":w.seed,"start":w.start,"ratio":ratio,"prices":prices,"events":events,
        "changes":changes,"posts":posts,"companies":companies,"extras":extras,"cash":cash,"firms_cash":firms,"negative":negative}),
    )
}
