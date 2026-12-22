//! The bank: loans, deposits and mortgages. Rates are estimates for Ukraine in 2019 (not
//! measured data); the rules of lending (income limits, down payment) are code, not opinion.

use crate::model::*;
use crate::time::SimTime;
use crate::world::Resident;

pub const DEPOSIT_APR: f32 = 0.12;
pub const CONSUMER_APR: f32 = 0.35;
pub const MORTGAGE_APR: f32 = 0.19;
/// Share of net income that may go into loan payments.
const MAX_PAYMENT_SHARE: f64 = 0.4;
pub const MIN_DOWN_PAYMENT: f64 = 0.2;
pub const MIN_CREDIT: f32 = 30.0;

/// Fixed monthly payment of an annuity loan.
pub fn annuity(principal: i64, apr: f32, months: u32) -> i64 {
    let r = apr as f64 / 12.0;
    let n = months.max(1) as f64;
    if r <= 0.0 {
        return (principal as f64 / n).ceil() as i64;
    }
    (principal as f64 * r / (1.0 - libm::pow(1.0 + r, -n))).ceil() as i64
}

/// Monthly net income the bank counts: pay after tax, in nominal money.
pub fn net_income(r: &Resident, net_ratio: f64, price_level: f64) -> i64 {
    (r.wage_minor as f64 * net_ratio * price_level.max(1.0)).round() as i64
}

pub fn monthly_payments(r: &Resident) -> i64 {
    r.loans.iter().map(|l| l.payment_minor).sum()
}

/// Why the bank would say no, or None if it lends.
pub fn refusal(r: &Resident, now: SimTime, income: i64, extra_payment: i64, share: f64) -> Option<String> {
    if r.age(now) < 18 {
        return Some("the bank lends only to adults".into());
    }
    if r.bankrupt_until.is_some_and(|u| u > now) {
        return Some("a recent bankruptcy: no bank will lend yet".into());
    }
    if r.credit < MIN_CREDIT {
        return Some(format!("credit history too poor (score {:.0}, needs {:.0})", r.credit, MIN_CREDIT));
    }
    if income <= 0 {
        return Some("no proven income".into());
    }
    if (monthly_payments(r) + extra_payment) as f64 > income as f64 * share {
        return Some(format!("payments would exceed {:.0}% of income", share * 100.0));
    }
    None
}

pub fn new_loan_id(r: &Resident) -> u32 {
    r.loans.iter().map(|l| l.id).max().unwrap_or(0) + 1 + r.life.loans_taken
}

/// One month of one loan: (interest, principal) paid, from the remaining principal.
pub fn month_split(l: &Loan) -> (i64, i64) {
    let interest = (l.principal_minor as f64 * l.apr as f64 / 12.0).round() as i64;
    let principal = if l.months_left <= 1 { l.principal_minor } else { (l.payment_minor - interest).clamp(0, l.principal_minor) };
    (interest, principal)
}
