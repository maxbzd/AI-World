//! Illness and treatment. Hazards and cure rates are estimates shaped like real epidemiology
//! (age, season, lifestyle), not measured data; prices come from the catalog.

use crate::model::*;
use crate::rng::Rng;
use crate::time::SimTime;
use crate::world::Resident;

pub struct Kind {
    pub id: &'static str,
    pub ru: &'static str,
    pub chronic: bool,
    /// Health points lost a month per severity level while untreated.
    pub drain: f32,
    /// Chance a month ends the condition, untreated and treated (chronic ones are only managed).
    pub heal_untreated: f64,
    pub heal_treated: f64,
    /// What a month of treatment costs, in base-year UAH.
    pub treatment_uah: f64,
}

pub const KINDS: [Kind; 9] = [
    Kind { id: "cold", ru: "ОРВИ", chronic: false, drain: 1.2, heal_untreated: 0.75, heal_treated: 0.92, treatment_uah: 600.0 },
    Kind { id: "flu", ru: "грипп", chronic: false, drain: 2.0, heal_untreated: 0.5, heal_treated: 0.8, treatment_uah: 1200.0 },
    Kind { id: "injury", ru: "травма", chronic: false, drain: 1.8, heal_untreated: 0.3, heal_treated: 0.6, treatment_uah: 2500.0 },
    Kind { id: "hypertension", ru: "гипертония", chronic: true, drain: 0.8, heal_untreated: 0.0, heal_treated: 0.0, treatment_uah: 700.0 },
    Kind { id: "diabetes", ru: "диабет", chronic: true, drain: 1.2, heal_untreated: 0.0, heal_treated: 0.0, treatment_uah: 2500.0 },
    Kind { id: "heart_disease", ru: "болезнь сердца", chronic: true, drain: 2.2, heal_untreated: 0.0, heal_treated: 0.0, treatment_uah: 4000.0 },
    Kind { id: "cancer", ru: "онкология", chronic: false, drain: 3.5, heal_untreated: 0.01, heal_treated: 0.1, treatment_uah: 40000.0 },
    Kind { id: "covid", ru: "COVID-19", chronic: false, drain: 2.4, heal_untreated: 0.55, heal_treated: 0.8, treatment_uah: 3500.0 },
    Kind { id: "depression", ru: "депрессия", chronic: false, drain: 0.0, heal_untreated: 0.12, heal_treated: 0.35, treatment_uah: 3000.0 },
];

pub fn kind(id: &str) -> Option<&'static Kind> {
    KINDS.iter().find(|k| k.id == id)
}

pub fn severity_ru(s: u8) -> &'static str {
    match s {
        0 | 1 => "лёгкая",
        2 => "средняя",
        _ => "тяжёлая",
    }
}

/// Is the condition under treatment at `now`?
pub fn treated(c: &Condition, now: SimTime) -> bool {
    c.treated_until.is_some_and(|u| u > now)
}

/// New conditions this month, drawn from age, health, season and mood.
pub fn onsets(r: &Resident, now: SimTime, rng: &mut Rng) -> Vec<Condition> {
    let age = r.age(now) as f64;
    let (_, month, _) = now.ymd();
    let winter = if matches!(month, 11 | 12 | 1 | 2 | 3) { 1.0 } else { 0.0 };
    let frailty = 1.0 + (60.0 - r.body.health as f64).max(0.0) / 40.0;
    let has = |id: &str| r.conditions.iter().any(|c| c.kind == id);
    let mut out = vec![];
    let real = r.real;
    let mut try_kind = |id: &str, p: f64, sev: u8, rng: &mut Rng| {
        if real && matches!(id, "cancer" | "heart_disease" | "diabetes" | "depression") {
            return;
        }
        if !has(id) && rng.chance(p.min(0.6)) {
            out.push(Condition { kind: id.to_string(), severity: sev, since: now, chronic: kind(id).map(|k| k.chronic).unwrap_or(false), treated_until: None });
        }
    };
    let sev = |rng: &mut Rng, lo: i64, hi: i64| rng.range(lo, hi + 1) as u8;
    // Official counts (Ukraine's public health centre, 2019) are only visits to a doctor, ~0.85% of adults a
    // month in January, so they are a lower bound; healthy adults really catch a few colds a year.
    try_kind("cold", (0.03 + 0.05 * winter) * frailty * (1.2 - r.body.fitness as f64 / 200.0), 1, rng);
    let s = sev(rng, 2, 3);
    try_kind("flu", (0.008 + 0.025 * winter) * frailty, s, rng);
    let s = sev(rng, 1, 3);
    try_kind("injury", 0.008 * (1.4 - r.body.fitness as f64 / 150.0), s, rng);
    if age >= 35.0 {
        try_kind("hypertension", 0.0002 * (age - 30.0) * frailty, 1, rng);
        try_kind("diabetes", 0.0001 * (age - 30.0) * frailty, 2, rng);
    }
    if age >= 45.0 {
        try_kind("heart_disease", 0.0001 * (age - 40.0) * frailty, 3, rng);
    }
    if age >= 35.0 {
        try_kind("cancer", 0.0000007 * (age - 25.0).powf(2.0) * frailty, 3, rng);
    }
    // The pandemic: the more widespread it is, the likelier; older and frailer people suffer more.
    let lvl = crate::history::covid_level(now);
    if lvl > 0.0 {
        let s = if age >= 60.0 || r.body.health < 50.0 { 3 } else if age >= 40.0 { 2 } else { 1 };
        try_kind("covid", 0.05 * lvl * frailty * (1.0 - 0.3 * crate::history::lockdown(now)), s, rng);
    }
    if r.body.mood < 32.0 {
        try_kind("depression", 0.07 + 0.05 * r.traits.neuroticism as f64, 2, rng);
    }
    out
}

/// What treating one condition costs this month, in base-year kopiykas.
pub fn treatment_minor(c: &Condition) -> i64 {
    let k = kind(&c.kind);
    (k.map(|k| k.treatment_uah).unwrap_or(1000.0) * 100.0 * (0.8 + 0.2 * c.severity as f64)).round() as i64
}
