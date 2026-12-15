//! Reconstruct active contracts and reconcile each wage transfer in append order.
use aiworld_core::{
    business,
    events::Event,
    model::{Delta, WorkSchedule},
    rng::Rng,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

fn cause(e: &Event, id: u32) -> &str {
    let label = |(rid, d): &(u32, Delta)| {
        if id != *rid {
            None
        } else {
            match d {
                Delta::Employ { .. } => Some("employ"),
                Delta::Quit => Some("quit"),
                Delta::Raise { .. } => Some("raise"),
                Delta::MoveCity { .. } => Some("move"),
                Delta::SetJob { .. } => Some("set_job"),
                _ => None,
            }
        }
    };
    match e {
        Event::ActionResolved { actions, .. } => actions
            .iter()
            .flat_map(|a| &a.effects)
            .filter_map(label)
            .last(),
        Event::Effects { effects, .. } => effects.iter().filter_map(label).last(),
        _ => None,
    }
    .unwrap_or_else(|| e.kind())
}

pub fn audit(s: &Sim) -> Result<Value> {
    let mut w = World::default();
    let mut changes = vec![];
    let mut ledger = vec![];
    let mut firms = vec![];
    let mut current = BTreeMap::new();
    let mut paykeys = BTreeSet::new();
    let mut salaries = BTreeMap::<u32, i64>::new();
    let mut expected = BTreeSet::new();
    let mut paid = BTreeSet::new();
    let mut last = None;
    let mut event_count = 0;
    let mut active_contract = BTreeMap::<u32, i64>::new();
    let mut firm_events = BTreeMap::<u32, i64>::new();
    for (t, e) in s.store.load_events()? {
        event_count += 1;
        let seq = event_count;
        let mut amounts = BTreeMap::<u32, (i64, i64, i64, i64)>::new();
        let infl = s.pack.inflation_at(t);
        let ratio = s.pack.world.demographics.net_wage_ratio;
        let initial = ledger.len();
        let mut payment = |id: u32, payer: Option<u32>, amount: i64| -> Result<()> {
            let r = &w.residents[&id];
            ensure!(
                r.alive
                    && r.employer == payer
                    && (r.wage_minor > 0 || (payer.is_some() && r.wage_minor == 0)),
                "source {seq}"
            );
            let gross = r.wage_minor as f64 * infl;
            ensure!(
                amount == (gross * ratio).round() as i64 && paykeys.insert((t, id, payer)),
                "wrong net or repeat {seq}"
            );
            let seq_contract = active_contract[&id];
            let datum = amounts
                .entry(id)
                .or_insert((r.cash_minor, r.life.earned_wages, 0, 0));
            datum.2 += amount;
            *salaries.entry(id).or_default() += amount;
            ledger.push(json!({"seq":seq,"tick":t.0,"at":t.date_string(),"person":id,"payer":payer,"source":e.kind(),
                "basis_seq":seq_contract,"firm_seq":payer.and_then(|x|firm_events.get(&x)),"period":null,
                "base":r.wage_minor,"gross_rounded":gross.round() as i64,"net":amount,
                "before":r.cash_minor,"after":null,"dividends":0}));
            Ok(())
        };
        let mut check_cash = None;
        match &e {
            Event::Payday { id, amount_minor } => {
                ensure!(t.ymd().2 == 5 && t.minute_of_day() == 480);
                if last != Some(t) {
                    last = Some(t);
                    for r in w
                        .residents
                        .values()
                        .filter(|r| r.alive && r.employer.is_none() && r.wage_minor > 0)
                    {
                        expected.insert((t, r.id));
                    }
                }
                paid.insert((t, *id));
                payment(*id, None, *amount_minor)?;
            }
            Event::BusinessMonthly {
                id,
                wages,
                dividends,
                revenue_minor,
                costs_minor,
                profit_minor,
                ..
            } => {
                let b = &w.businesses[id];
                ensure!(
                    t.ymd().2 == 1
                        && t.minute_of_day() == 0
                        && b.open
                        && b.employees.len() == wages.len()
                );
                for &(rid, net) in wages {
                    ensure!(b.employees.get(&rid) == Some(&w.residents[&rid].wage_minor));
                    payment(rid, Some(*id), net)?;
                }
                for &(rid, value) in dividends {
                    let r = &w.residents[&rid];
                    amounts
                        .entry(rid)
                        .or_insert((r.cash_minor, r.life.earned_wages, 0, 0))
                        .3 += value;
                }
                let div = dividends.iter().map(|(_, v)| v).sum::<i64>();
                let residual = revenue_minor - costs_minor - profit_minor;
                ensure!(residual.abs() <= 1);
                let after = b.cash_minor + profit_minor - div - b.sales_month;
                firms.push(json!({"seq":seq,"tick":t.0,"payer":id,"before":b.cash_minor,"revenue":revenue_minor,
                    "costs":costs_minor,"profit":profit_minor,"dividends":div,"sales_already_credited":b.sales_month,
                    "after":after,"rounding":residual}));
                check_cash = Some((*id, after));
            }
            _ => {}
        }
        if let Some((bid, _)) = check_cash {
            // Reprice contractual expenditure with the same keyed draw at this close.
            w.now = t;
            let mut rng = Rng::keyed(w.seed, &[0xB125, bid as u64, t.0 as u64]);
            let m = business::month(&s.pack, &w, &w.businesses[&bid], t, &mut rng);
            if let Event::BusinessMonthly {
                revenue_minor,
                costs_minor,
                profit_minor,
                wages,
                dividends,
                ..
            } = &e
            {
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
                    "full close {seq}"
                );
            }
        }
        w.apply(t, &e);
        if let Some((id, due)) = check_cash {
            ensure!(w.businesses[&id].cash_minor == due, "till {seq}")
        }
        for (&rid, &(before, earned, net, div)) in &amounts {
            let r = &w.residents[&rid];
            ensure!(
                r.cash_minor == before + net + div && r.life.earned_wages == earned + net,
                "wallet {seq}"
            );
        }
        for row in &mut ledger[initial..] {
            let rid = row["person"].as_u64().unwrap() as u32;
            row["after"] = json!(w.residents[&rid].cash_minor);
            row["dividends"] = json!(amounts[&rid].3);
        }
        for &bid in w.businesses.keys() {
            firm_events.entry(bid).or_insert(seq);
        }
        for r in w.residents.values() {
            let schedule = r
                .occupation
                .as_ref()
                .map_or(WorkSchedule::FullTime, |o| o.schedule);
            let state = (r.employer, r.wage_minor, r.alive, schedule, r.job_since);
            if current.get(&r.id) != Some(&state) {
                current.insert(r.id, state);
                active_contract.insert(r.id, seq);
                let company = r.employer.map(|bid| &w.businesses[&bid]);
                if let Some(f) = company {
                    ensure!(r.alive && f.open && f.employees.get(&r.id) == Some(&r.wage_minor));
                }
                changes.push(
                    json!({"seq":seq,"tick":t.0,"at":t.date_string(),"person":r.id,"alive":r.alive,
                    "payer":r.employer,"base":r.wage_minor,"title":r.profession,"schedule":schedule,
                    "city":r.city,"firm_city":company.map(|f|&f.city),"reason":cause(&e,r.id)}),
                );
            }
        }
    }
    ensure!(expected == paid, "missing external entry");
    ensure!(w.digest() == s.world.digest(), "state mismatch");
    for r in w.residents.values() {
        ensure!(
            r.life.earned_wages == salaries.get(&r.id).copied().unwrap_or(0),
            "lifetime"
        );
    }
    let mut prices = BTreeMap::new();
    for date in [1, 5] {
        let mut at = s
            .world
            .start
            .next_monthly(date, if date == 1 { 0 } else { 480 });
        while at <= s.world.now {
            prices.insert(at.0, s.pack.inflation_at(at));
            at = at.next_monthly(date, at.minute_of_day());
        }
    }
    let days = s.world.now.0 / 1440;
    let minutes = (0..days)
        .map(|d| {
            let at = SimTime(d * 1440);
            [
                WorkSchedule::FullTime,
                WorkSchedule::PartTime,
                WorkSchedule::Shifts,
                WorkSchedule::Freelance,
            ]
            .map(|s| s.minutes(at))
        })
        .collect::<Vec<_>>();
    Ok(
        json!({"seed":w.seed,"days":days,"digest":format!("{:016x}",w.digest()),"prices":prices,"net_ratio":s.pack.world.demographics.net_wage_ratio,
        "minutes":minutes,"events":event_count,"changes":changes,"wages":ledger,"firms":firms}),
    )
}
