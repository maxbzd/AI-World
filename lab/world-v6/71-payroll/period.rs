//! Experimental accrual by time under a rate. Only compiled on the disposable copy.
//! A booking period is not inferred for historical untagged payroll events.
use crate::{
    pack::Pack,
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::Serialize;
use serde_json::{Value, json};
use std::collections::BTreeMap;

#[derive(Clone, Debug)]
struct Term {
    seq: u64,
    at: i64,
    since: Option<SimTime>,
    firm: Option<u32>,
    rate: i64,
    alive: bool,
    title: Option<String>,
    city: String,
}

#[derive(Clone, Debug, Default)]
pub(crate) struct Book {
    seq: u64,
    terms: BTreeMap<u32, Vec<Term>>,
}

#[derive(Serialize)]
struct Part {
    seq: u64,
    start: i64,
    end: i64,
    rate: i64,
    title: Option<String>,
    city: String,
}

#[derive(Serialize)]
pub(crate) struct Line {
    pub id: u32,
    pub gross: i64,
    pub net: i64,
    parts: Vec<Part>,
}

#[derive(Serialize)]
pub(crate) struct Sheet {
    start: i64,
    end: i64,
    payer: Option<u32>,
    pub lines: Vec<Line>,
}

impl Sheet {
    pub fn tag(&self, one: Option<&Line>) -> Value {
        let rows = one.map_or(self.lines.as_slice(), std::slice::from_ref);
        json!({"method":"calendar-v1", "start":self.start, "end":self.end,
               "payer":self.payer, "lines":rows})
    }
}

const SCALE: i128 = 1_000_000_000;

fn amount(units: i128, price: i128, ratio: i128, duration: i64) -> Result<i64> {
    let denom = i128::from(duration) * SCALE * SCALE;
    let value = units
        .checked_mul(price)
        .and_then(|n| n.checked_mul(ratio))
        .and_then(|n| n.checked_add(denom / 2))
        .context("payroll overflow")?;
    Ok(i64::try_from(value / denom)?)
}

impl Book {
    pub fn header(store: &crate::store::Store) -> Result<Self> {
        let mut book = Self::default();
        store.visit_events(|seq, _, event| {
            if matches!(
                event,
                crate::events::Event::WorldCreated { .. } | crate::events::Event::Reseeded { .. }
            ) {
                book.seq = seq as u64;
            }
            Ok(())
        })?;
        Ok(book)
    }

    // Called once for each applied event, including when reopening. A single event's
    // multiple deltas take no time between them; keep only its final state.
    pub fn observe(&mut self, at: SimTime, residents: &BTreeMap<u32, Resident>) {
        self.seq += 1;
        for (&id, r) in residents {
            let terms = self.terms.entry(id).or_default();
            if terms.last().is_some_and(|p| {
                (p.firm, p.rate, p.since, p.alive)
                    == (r.employer, r.wage_minor, r.job_since, r.alive)
                    && p.title == r.profession
                    && p.city == r.city
            }) {
                continue;
            }
            terms.push(Term {
                seq: self.seq,
                at: at.0,
                since: r.job_since,
                firm: r.employer,
                rate: r.wage_minor,
                alive: r.alive,
                title: r.profession.clone(),
                city: r.city.clone(),
            });
        }
    }

    pub fn settle(&self, w: &World, pack: &Pack, t: SimTime, payer: Option<u32>) -> Result<Sheet> {
        let (y, m, _) = t.ymd();
        let end = SimTime::from_ymd(y, m, 1);
        let (yy, mm, _) = end.plus_days(-1).ymd();
        let start = SimTime::from_ymd(yy, mm, 1);
        let mut sheet = Sheet {
            start: start.0,
            end: end.0,
            payer,
            lines: vec![],
        };
        if start < w.start {
            return Ok(sheet);
        }
        let price = (pack.inflation_at(t) * SCALE as f64).round() as i128;
        let ratio = (pack.world.demographics.net_wage_ratio * SCALE as f64).round() as i128;
        ensure!(
            price > 0 && (1..=SCALE).contains(&ratio),
            "invalid payroll price"
        );
        for (&id, terms) in &self.terms {
            if !w.residents[&id].alive {
                continue; // no estate policy; the independent audit records unresolved shares
            }
            let mut units = 0i128;
            let mut parts = vec![];
            for (i, p) in terms.iter().enumerate() {
                let next = terms.get(i + 1).map_or(i64::MAX, |x| x.at);
                ensure!(
                    next >= p.at && p.rate >= 0,
                    "ambiguous terms #{id}/{}",
                    p.seq
                );
                let a = start.0.max(p.at);
                let b = end.0.min(next);
                if a >= b || !p.alive || p.firm != payer || p.rate == 0 {
                    continue;
                }
                units += i128::from(p.rate) * i128::from(b - a);
                parts.push(Part {
                    seq: p.seq,
                    start: a,
                    end: b,
                    rate: p.rate,
                    title: p.title.clone(),
                    city: p.city.clone(),
                });
            }
            if !parts.is_empty() {
                let gross = amount(units, price, SCALE, end.0 - start.0)?;
                let net = amount(units, price, ratio, end.0 - start.0)?;
                sheet.lines.push(Line {
                    id,
                    gross,
                    net,
                    parts,
                });
            }
        }
        Ok(sheet)
    }
}
