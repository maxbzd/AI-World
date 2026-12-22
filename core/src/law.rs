//! Crime and punishment. Odds, takings and sentences are estimates shaped by the Criminal Code
//! of Ukraine in broad strokes, not legal advice or measured data.

use crate::rng::Rng;

pub struct Crime {
    pub id: &'static str,
    pub ru: &'static str,
    /// Chance the attempt goes unnoticed on the spot.
    pub success: f64,
    /// Median take in base-year UAH (0 for crimes with no gain).
    pub take_uah: f64,
    pub take_sigma: f64,
    /// A victim (a resident) is needed and loses what the criminal takes.
    pub needs_victim: bool,
}

pub const CRIMES: [Crime; 4] = [
    Crime { id: "theft", ru: "кража", success: 0.65, take_uah: 12_000.0, take_sigma: 0.8, needs_victim: false },
    Crime { id: "fraud", ru: "мошенничество", success: 0.5, take_uah: 80_000.0, take_sigma: 1.0, needs_victim: false },
    Crime { id: "drugs", ru: "наркоторговля", success: 0.6, take_uah: 35_000.0, take_sigma: 0.7, needs_victim: false },
    Crime { id: "violence", ru: "нападение", success: 0.55, take_uah: 0.0, take_sigma: 0.0, needs_victim: true },
];

pub fn crime(id: &str) -> Option<&'static Crime> {
    let id = id.trim().to_lowercase();
    CRIMES.iter().find(|c| c.id == id).or_else(|| match id.as_str() {
        "steal" | "robbery" | "burglary" | "pickpocket" => CRIMES.iter().find(|c| c.id == "theft"),
        "scam" | "forgery" | "embezzlement" => CRIMES.iter().find(|c| c.id == "fraud"),
        "drug_dealing" | "narcotics" | "dealing" => CRIMES.iter().find(|c| c.id == "drugs"),
        "assault" | "fight" | "beating" => CRIMES.iter().find(|c| c.id == "violence"),
        _ => None,
    })
}

pub fn ru(id: &str) -> &'static str {
    CRIMES.iter().find(|c| c.id == id).map(|c| c.ru).unwrap_or("правонарушение")
}

/// What the court decides: (fine in base-year UAH, prison months). Repeat offenders are treated
/// more harshly.
pub fn sentence(kind: &str, prior: u32, rng: &mut Rng) -> (f64, u32) {
    let harsh = 1.0 + 0.3 * prior as f64;
    let (fine, months) = match kind {
        "theft" => {
            if rng.chance(0.6 / harsh) { (rng.range(5_000, 25_000) as f64, 0) } else { (0.0, rng.range(6, 37) as u32) }
        }
        "fraud" => {
            if rng.chance(0.3 / harsh) { (rng.range(50_000, 150_000) as f64, 0) } else { (0.0, rng.range(12, 61) as u32) }
        }
        "drugs" => (0.0, rng.range(24, 97) as u32),
        "violence" => {
            if rng.chance(0.35 / harsh) { (rng.range(8_000, 30_000) as f64, 0) } else { (0.0, rng.range(6, 49) as u32) }
        }
        _ => (rng.range(2_000, 10_000) as f64, 0),
    };
    (fine, (months as f64 * harsh.min(2.0)).round() as u32)
}
