//! Business economics, as arithmetic. Any business a resident can describe is classified into an
//! archetype; from there demand, costs, staffing and survival come from the pack's numbers, a
//! market-fit rating of the idea, the owner's skill, reputation, marketing and luck. Nothing here
//! asks a language model for a number.

pub mod pilot;

use crate::model::*;
use crate::pack::{Archetype, Pack};
use crate::rng::Rng;
use crate::time::SimTime;
use crate::world::{Business, World};

#[derive(Clone, Debug)]
pub struct MonthResult {
    pub revenue_minor: i64,
    pub costs_minor: i64,
    pub profit_minor: i64,
    pub wages: Vec<(ResidentId, i64)>,
    pub dividends: Vec<(ResidentId, i64)>,
    pub reputation_d: f32,
}

fn archetype_of<'a>(pack: &'a Pack, b: &Business) -> &'a Archetype {
    pack.archetype(&b.archetype).or_else(|| pack.archetype("other")).expect("pack has an 'other' archetype")
}

fn district_index(pack: &Pack, district: &str) -> f64 {
    pack.world.district.iter().find(|d| d.id == district).map(|d| d.price_index).unwrap_or(1.0)
}

/// One month of a business: what it sold, what it cost, who got paid.
pub fn month(pack: &Pack, world: &World, b: &Business, t: SimTime, rng: &mut Rng) -> MonthResult {
    let arch = archetype_of(pack, b);
    let infl = pack.inflation_at(t);
    let didx = district_index(pack, &b.district);
    let age = b.months_open(t);
    // Customers take time to arrive: demand ramps up to maturity.
    let ramp = libm::pow(((age + 1.0) / arch.maturity_months).min(1.0), 1.5);
    let owner_skill = world.residents.get(&b.owner).map(|r| ["sales","strategy","management","pricing"].iter().map(|key|crate::life::effective(world,r,key,world.now) as f64).sum::<f64>()/400.0).unwrap_or(0.0);
    // How the idea is received is mostly a lasting trait of the business (a hit stays a hit, a dud
    // stays a dud); only a little of it changes month to month.
    let lasting = Rng::keyed(pack.hash, &[0x1A7, b.id as u64]).lognormal(1.0, arch.revenue_sigma * 0.85);
    let luck = lasting * rng.lognormal(1.0, 0.2);
    let skill_factor = (1.0 + arch.skill_weight * (owner_skill - 0.3)).max(0.3);
    // Other businesses of the same kind in the same district share the customers; prices above the
    // going rate lose units but earn more per unit; better products draw more.
    let competitors = world.businesses.values().filter(|o| o.open && o.id != b.id && o.archetype == b.archetype && o.city == b.city && o.district == b.district).count() as f64;
    let competition = 1.0 / (1.0 + 0.25 * competitors);
    let (price_ratio, avg_quality) = if b.products.is_empty() {
        (1.0, 0.5)
    } else {
        let n = b.products.len() as f64;
        let ratio: f64 = b
            .products
            .iter()
            .map(|p| pack.category(&p.category).map(|c| p.price_minor as f64 / pack.category_price_base_minor(c, p.quality, &b.district).max(1.0)).unwrap_or(1.0))
            .sum::<f64>()
            / n;
        (ratio.max(0.05), b.products.iter().map(|p| p.quality as f64).sum::<f64>() / n)
    };
    let units = libm::pow(price_ratio, -1.2).clamp(0.3, 2.2);
    let quality_factor = 0.7 + 0.6 * avg_quality;
    let demand = arch.revenue_median_uah * 100.0
        * competition
        * units
        * price_ratio
        * quality_factor
        * infl
        * libm::sqrt(didx)
        * luck
        * ramp
        * (0.3 + 1.4 * b.fit as f64)
        * (0.6 + b.reputation as f64 / 125.0)
        * (1.0 + b.marketing as f64)
        * skill_factor
        * crate::history::demand_factor(&b.archetype, t);
    // The owner counts as one and a half workers. A small operation rents smaller premises.
    let staff = 1.5 + b.employees.len() as f64;
    let capacity = arch.revenue_per_staff_uah * 100.0 * infl * staff;
    // Customers from the simulated population come on top of the city's background demand.
    let revenue = (demand + b.sales_month as f64).min(capacity);
    let scale = 0.35 + 0.65 * (staff / (arch.target_staff as f64 + 1.5)).min(1.0);

    // Direct cost follows the units sold, valued at the going price.
    let cogs = revenue / price_ratio * arch.cogs_ratio;
    let fixed = arch.fixed_costs_uah * 100.0 * infl * didx * scale;
    // One primary payment per calendar month, regardless of changes of payer.
    // Keep the same payees for employer costs and net receipts.
    let due = b.employees.iter().filter(|(id, _)| !crate::vocation::paid(world, **id, t));
    let gross_wages: f64 = due.clone().map(|(_, w)| *w as f64 * infl).sum();
    let tax = revenue * pack.social.business_tax_rate;
    let costs = cogs + fixed + gross_wages + tax;
    let profit = revenue - costs;

    let net = pack.world.demographics.net_wage_ratio;
    let wages: Vec<(ResidentId, i64)> = due.map(|(r, w)| (*r, (*w as f64 * infl * net).round() as i64)).collect();

    // Profit is paid out only when the business keeps a cushion of two months' fixed costs and wages.
    let mut dividends = Vec::new();
    if profit > 0.0 && (b.cash_minor as f64 + profit) > 2.0 * (fixed + gross_wages) {
        let pool = profit * pack.social.dividend_share;
        for (rid, share) in &b.stakes {
            dividends.push((*rid, (pool * *share as f64).round() as i64));
        }
        dividends.push((b.owner, (pool * b.owner_share() as f64).round() as i64));
    }

    let reputation_d = ((if profit > 0.0 { 1.5 } else { -2.0 }) + rng.normal()).clamp(-6.0, 6.0) as f32;
    MonthResult {
        revenue_minor: revenue.round() as i64,
        costs_minor: costs.round() as i64,
        profit_minor: profit.round() as i64,
        wages,
        dividends,
        reputation_d,
    }
}

/// Why a business closes this month, if it does: money gone for three months, or the plain risk
/// of failure that every kind of business carries.
pub fn closure_reason(pack: &Pack, b: &Business, rng: &mut Rng) -> Option<String> {
    if b.months_loss >= 3 {
        return Some("ran out of money".to_string());
    }
    let arch = archetype_of(pack, b);
    if rng.chance(arch.monthly_failure_hazard) {
        return Some("the owner gave up under market pressure".to_string());
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;
    use std::path::Path;

    fn pack() -> Pack {
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
    }

    fn biz(archetype: &str, cash_minor: i64, fit: f32, founded: SimTime) -> Business {
        Business {
            id: 1,
            name: "Test".into(),
            archetype: archetype.into(),
            pitch: String::new(),
            owner: 1,
            city: "kyiv".into(),
            district: "podilskyi".into(),
            founded,
            cash_minor,
            fit,
            target_staff: 2,
            wage_minor: 1_100_000,
            employees: BTreeMap::new(),
            stakes: BTreeMap::new(),
            reputation: 50.0,
            marketing: 0.0,
            open: true,
            closed: None,
            revenue_last: 0,
            profit_last: 0,
            months_loss: 0,
            funding_ask: None,
            products: vec![],
            sales_month: 0,
            float_pct: 0.0,
        }
    }

    #[test]
    fn mature_good_idea_earns_more_than_a_new_bad_one() {
        let p = pack();
        let w = World::default();
        let t = SimTime::from_ymd(2019, 9, 1);
        let avg = |b: &Business| -> f64 { (0..400).map(|i| month(&p, &w, b, t, &mut Rng::keyed(5, &[i])).revenue_minor as f64).sum::<f64>() / 400.0 };
        let mature_good = biz("food_venue", 50_000_000, 0.9, SimTime::from_ymd(2018, 1, 1));
        let new_bad = biz("food_venue", 50_000_000, 0.1, SimTime::from_ymd(2019, 8, 15));
        assert!(avg(&mature_good) > 2.0 * avg(&new_bad));
    }

    #[test]
    #[ignore]
    fn print_economics() {
        // Lifecycle: 300 new businesses per archetype with random idea quality, typical capital, no staff.
        let p = pack();
        let w = World::default();
        for a in &p.archetypes {
            let (mut alive12, mut alive24, mut total_profit) = (0, 0, 0.0f64);
            for i in 0..300u32 {
                let mut r0 = Rng::keyed(77, &[i as u64, 1]);
                let mut b = biz(&a.id, (a.startup_capital_uah * 100.0) as i64, (0.1 + 0.8 * r0.f64()) as f32, SimTime::from_ymd(2019, 1, 1));
                b.id = i + 1;
                let mut closed_at = 99;
                for m in 0..24i64 {
                    let t = SimTime::from_ymd(2019, 1, 1).plus_days(31 * (m + 1));
                    let mut rng = Rng::keyed(5, &[b.id as u64, m as u64]);
                    let res = month(&p, &w, &b, t, &mut rng);
                    let paid: i64 = res.dividends.iter().map(|(_, x)| *x).sum();
                    b.cash_minor += res.profit_minor - paid;
                    b.reputation = (b.reputation + res.reputation_d).clamp(0.0, 100.0);
                    b.months_loss = if b.cash_minor < 0 { b.months_loss + 1 } else { 0 };
                    total_profit += paid as f64 / 100.0;
                    if closure_reason(&p, &b, &mut rng).is_some() {
                        closed_at = m;
                        break;
                    }
                }
                if closed_at >= 12 { alive12 += 1; }
                if closed_at >= 24 { alive24 += 1; }
            }
            println!("{:18} alive after 12 months {:>3.0}%  after 24 months {:>3.0}%  avg owner payout over 24m {:>9.0} UAH", a.id, alive12 as f64 / 3.0, alive24 as f64 / 3.0, total_profit / 300.0);
        }
    }

    #[test]
    fn staff_raise_capacity_and_get_paid() {
        let p = pack();
        let w = World::default();
        let t = SimTime::from_ymd(2019, 9, 1);
        let mut b = biz("food_venue", 50_000_000, 0.9, SimTime::from_ymd(2018, 1, 1));
        b.employees.insert(7, 1_100_000);
        let r = month(&p, &w, &b, t, &mut Rng::keyed(1, &[1]));
        assert_eq!(r.wages.len(), 1);
        assert!(r.wages[0].1 > 0 && r.wages[0].1 < 1_100_000 * 2);
        assert!(r.costs_minor > 0);
    }

    #[test]
    fn dividends_follow_ownership_and_need_a_cushion() {
        let p = pack();
        let w = World::default();
        let t = SimTime::from_ymd(2019, 9, 1);
        let mut rich = biz("consulting", 50_000_000, 0.9, SimTime::from_ymd(2018, 1, 1));
        rich.stakes.insert(9, 0.25);
        let r = (0..50).map(|i| month(&p, &w, &rich, t, &mut Rng::keyed(2, &[i]))).find(|r| r.profit_minor > 0).expect("a profitable month");
        let owner = r.dividends.iter().find(|(id, _)| *id == 1).unwrap().1;
        let investor = r.dividends.iter().find(|(id, _)| *id == 9).unwrap().1;
        assert!(owner > 2 * investor, "owner holds 75% against 25%");
        // A business with heavy fixed costs and an empty till pays nothing out of a thin profit.
        let broke = biz("food_venue", 0, 0.9, SimTime::from_ymd(2018, 1, 1));
        let thin: Vec<MonthResult> = (0..400)
            .map(|i| month(&p, &w, &broke, t, &mut Rng::keyed(2, &[i])))
            .filter(|r| r.profit_minor > 0 && r.profit_minor < 8_000_000)
            .collect();
        assert!(!thin.is_empty(), "expected some thinly profitable months");
        assert!(thin.iter().all(|r| r.dividends.is_empty()), "no payout without a cushion");
    }

    #[test]
    fn three_months_without_money_closes_a_business() {
        let p = pack();
        let mut b = biz("other", -1, 0.5, SimTime::from_ymd(2019, 1, 1));
        b.months_loss = 3;
        assert!(closure_reason(&p, &b, &mut Rng::keyed(1, &[1])).is_some());
        b.months_loss = 0;
        let closed = (0..2000).filter(|i| closure_reason(&p, &b, &mut Rng::keyed(1, &[*i])).is_some()).count();
        assert!(closed > 10 && closed < 120, "about 2.5% a month: {closed}/2000");
    }
}
