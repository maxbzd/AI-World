//! Alternatives are ranked against the same explicit outside option and time envelope.
use super::*;
use crate::rng::mix;

#[derive(Debug, Clone, Copy, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Policy {
    Economy,
    Fit,
    /// Same preferences; avoid churning between weekly and monthly plans.
    Steady,
}

#[derive(Debug, Clone, Serialize)]
pub struct Decision {
    pub budget_minutes: u8,
    pub wanted_days: u8,
    pub wanted_pct: u8,
    pub actions: Vec<(Id, Command)>,
}

struct Candidate {
    id: Id,
    score: i64,
    price: i64,
    cost: u8,
    days: u8,
    fit: i64,
    private: bool,
}
fn outlay(p: &Product, u: &Usage, t: i64) -> i64 {
    if u.paid_through > t {
        return 0;
    }
    match p.edition().unwrap().price {
        Price::Free => 0,
        Price::Subscription { amount_minor } | Price::Commission { amount_minor, .. } => {
            amount_minor
        }
    }
}

/// Decide once per observation window. No access to messages, private profiles or
/// external audience estimates. Only explicit positive reviews can exert peer influence.
pub fn choose(w: &World, rid: u32, policy: Policy) -> Option<Decision> {
    let at = w.now.0;
    let r = w.residents.get(&rid)?;
    if !crate::life::available(r, w.now) || r.real {
        return None;
    }
    let seed = mix(w.seed, rid as u64);
    let draw = mix(seed, (at / DAY) as u64);
    let budget = (8 + (draw % 17) as u8).min(trade::CAP.saturating_sub(w.market.spent(rid, at)));
    let wanted_days = if r.cash_minor < r.wage_minor / 2 || draw % 5 <= 1 {
        7
    } else {
        30
    };
    let wanted_pct = if r.loans.is_empty() {
        10 + (seed % 21) as u8
    } else {
        35
    };
    let mut d = Decision {
        budget_minutes: budget,
        wanted_days,
        wanted_pct,
        actions: vec![],
    };
    let need = seed % 9 != 0 && draw % 11 >= 2 && r.body.energy > 15.;
    let mut left = budget;
    let mut cash = r.cash_minor.max(0);
    let mut candidates = vec![];
    for p in w
        .market
        .products
        .values()
        .filter(|p| p.status(w, at) == Status::Live)
    {
        let e = p.edition()?;
        let u = p.users.get(&rid).cloned().unwrap_or_default();
        if !need
            || u.dismissed == Some(p.releases.len())
            || u.last().is_some_and(|m| m / DAY == at / DAY)
        {
            continue;
        }
        let price = outlay(p, &u, at);
        if price > cash || (price > 0 && p.team.iter().any(|s| s.owner == Owner::Resident(rid))) {
            continue;
        }
        if let Price::Commission { provider, .. } = e.price
            && price > 0
            && (provider == rid || !trade::valid_owner(w, Owner::Resident(provider)))
        {
            continue;
        }
        let cost = e.minutes + if u.installed { 0 } else { 2 } + if u.registered { 0 } else { 3 };
        if cost > budget {
            continue;
        }
        let fit = 50
            - (e.horizon_days.abs_diff(wanted_days) as i64)
            - (e.reserve_pct.abs_diff(wanted_pct) as i64);
        let familiar = r
            .relations
            .iter()
            .filter(|&(id, affinity)| {
                *affinity > 0.
                    && p.users.get(id).is_some_and(|other| {
                        other.active(at, 30) && other.stars.is_some_and(|n| n >= 4)
                    })
            })
            .take(3)
            .count() as i64;
        let inertia = if u.installed && u.active(at, 14) {
            5
        } else {
            0
        };
        let cost_penalty = price / 100 + price.saturating_mul(150) / cash.max(1);
        let score = match policy {
            Policy::Economy => 48 - cost_penalty - cost as i64 * 2,
            Policy::Fit | Policy::Steady => {
                fit + 6 * familiar + inertia - cost_penalty - cost as i64
            }
        };
        let private = !u.registered && mix(seed, p.id) % 100 < (r.traits.neuroticism * 28.) as u64;
        candidates.push(Candidate {
            id: p.id,
            score,
            price,
            cost,
            days: e.horizon_days,
            fit,
            private,
        });
    }
    candidates.sort_by_key(|c| (std::cmp::Reverse(c.score), mix(seed, c.id)));
    let mut primary = None;
    for c in candidates {
        let p = &w.market.products[&c.id];
        let u = p.users.get(&rid).cloned().unwrap_or_default();
        if c.score <= 0 || c.cost > left || c.price > cash {
            continue;
        }
        // A second product is useful only for a different planning horizon.
        if let Some(h) = primary
            && (h == c.days || draw % 4 != 0 || c.score < 10)
        {
            continue;
        }
        if !u.installed {
            d.actions.push((c.id, Command::Install));
        }
        if c.private {
            d.actions.push((c.id, Command::Decline));
            left -= 2;
            continue;
        }
        if !u.registered {
            d.actions.push((c.id, Command::Register));
        }
        if c.price > 0 && matches!(p.edition()?.price, Price::Subscription { .. }) {
            d.actions.push((
                c.id,
                if u.recurring {
                    Command::Renew
                } else {
                    Command::Subscribe
                },
            ));
        }
        d.actions.push((c.id, Command::Visit));
        cash -= c.price;
        left -= c.cost;
        if u.stars.is_none() && left > 0 && r.traits.extraversion > 0.52 && c.fit >= 25 {
            d.actions.push((
                c.id,
                Command::Rate {
                    stars: if c.fit > 39 { 5 } else { 4 },
                },
            ));
            left -= 1;
        }
        if primary.is_some() {
            break;
        }
        primary = Some(c.days);
    }
    for p in w.market.products.values() {
        let Some(u) = p.users.get(&rid) else { continue };
        if !u.installed || d.actions.iter().any(|(id, _)| *id == p.id) {
            continue;
        }
        let dormant = u.last().is_some_and(|m| match policy {
            Policy::Steady => at - m >= PERIOD && u.paid_through <= at,
            _ => {
                at - m
                    >= if primary.is_some() {
                        14 * DAY
                    } else {
                        28 * DAY
                    }
            }
        });
        if p.status(w, at) == Status::Closed || dormant {
            d.actions.push((p.id, Command::Uninstall));
        } else if u.recurring && u.paid_through <= at + 7 * DAY {
            d.actions.push((p.id, Command::Cancel));
        }
    }
    Some(d)
}
