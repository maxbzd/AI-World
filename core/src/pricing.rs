//! Prices come from data and arithmetic, never from a language model's memory.
//! A model may propose a price for something missing from the catalog, but the proposal is
//! accepted only inside the plausible band computed from real category data.

use crate::model::*;
use crate::pack::{District, Item, Pack};
use crate::rng::Rng;
use crate::time::SimTime;

/// One-sided 99th percentile of the standard normal: the edge of what a proposed price may be.
const Z99: f64 = 2.326;
/// Generated quotes are clipped strictly inside that band, so rounding to a whole kopiyka can
/// never push one of our own prices outside what the guard accepts.
const Z_QUOTE: f64 = 2.30;

impl Pack {
    pub fn item(&self, category: &str, tier: Tier) -> Option<&Item> {
        self.items.iter().find(|i| i.category == category && i.tier == tier)
    }

    /// The requested tier, or the standard one if that tier is not listed.
    pub fn item_or_standard(&self, category: &str, tier: Tier) -> Option<&Item> {
        self.item(category, tier).or_else(|| self.item(category, Tier::Standard))
    }

    /// The catalog category a free-text name most resembles ("gym membership" -> a gym item),
    /// matching words by their first five letters. None when nothing overlaps.
    pub fn nearest_category(&self, text: &str) -> Option<String> {
        let stem = |w: &str| w.chars().take(5).collect::<String>().to_lowercase();
        let words = |t: &str| -> Vec<String> { t.split(|c: char| !c.is_alphanumeric()).filter(|w| w.len() >= 3).map(stem).collect() };
        let want = words(text);
        if want.is_empty() {
            return None;
        }
        let mut best: Option<(usize, usize, String)> = None;
        let mut seen = std::collections::BTreeSet::new();
        for it in &self.items {
            if !seen.insert(it.category.clone()) {
                continue;
            }
            let have = words(&it.category);
            let score = want.iter().filter(|w| have.contains(w)).count();
            if score == 0 {
                continue;
            }
            let key = (score, usize::MAX - it.category.len());
            if best.as_ref().is_none_or(|b| key > (b.0, b.1)) {
                best = Some((score, usize::MAX - it.category.len(), it.category.clone()));
            }
        }
        best.map(|b| b.2)
    }

    /// Price level at time `t`, linearly interpolated between 1 January anchors.
    /// Held flat before the first and after the last anchor.
    pub fn inflation_at(&self, t: SimTime) -> f64 {
        let (y, _, _) = t.ymd();
        let first = self.inflation[0];
        let last = *self.inflation.last().unwrap();
        if y < first.0 {
            return first.1;
        }
        if y >= last.0 {
            return last.1;
        }
        let a = self.inflation.iter().rev().find(|(yy, _)| *yy <= y).unwrap();
        let b = self.inflation.iter().find(|(yy, _)| *yy > y).unwrap_or(a);
        let t0 = SimTime::from_ymd(a.0, 1, 1).0 as f64;
        let t1 = SimTime::from_ymd(b.0, 1, 1).0 as f64;
        let frac = ((t.0 as f64 - t0) / (t1 - t0)).clamp(0.0, 1.0);
        a.1 + (b.1 - a.1) * frac
    }

    pub fn district_index(&self, district: &str) -> f64 {
        self.world.district.iter().find(|d: &&District| d.id == district).map(|d| d.price_index).unwrap_or(1.0)
    }

    /// Expected (median) price in kopiykas for this item here and now.
    pub fn expected_minor(&self, item: &Item, district: &str, t: SimTime) -> f64 {
        item.median * 100.0 * self.district_index(district) * self.inflation_at(t)
    }

    /// A concrete price: the expected one times a log-normal draw, clipped just inside the 1st..99th percentile.
    pub fn quote(&self, item: &Item, district: &str, t: SimTime, rng: &mut Rng) -> PriceInfo {
        let z = rng.normal().clamp(-Z_QUOTE, Z_QUOTE);
        let minor = (self.expected_minor(item, district, t) * libm::exp(item.sigma * z)).round() as i64;
        PriceInfo {
            category: item.category.clone(),
            tier: item.tier,
            minor: minor.max(1),
            provenance: item.provenance,
            confidence: item.confidence,
        }
    }

    /// Guard for a price proposed by a model: accepted only inside the plausible band.
    pub fn check_proposed(&self, item: &Item, district: &str, t: SimTime, proposed_minor: i64) -> Result<(), String> {
        if proposed_minor <= 0 {
            return Err("price must be positive".into());
        }
        let z = libm::log(proposed_minor as f64 / self.expected_minor(item, district, t)) / item.sigma;
        if z.abs() > Z99 {
            Err(format!(
                "proposed price {proposed_minor} is {z:+.1} sigma from the expected {:.0} for {}",
                self.expected_minor(item, district, t),
                item.category
            ))
        } else {
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;

    fn pack() -> Pack {
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
    }

    #[test]
    fn inflation_interpolates_and_holds() {
        let p = pack();
        assert!((p.inflation_at(SimTime::from_ymd(2019, 1, 1)) - p.inflation[0].1).abs() < 1e-9);
        let mid = p.inflation_at(SimTime::from_ymd(2019, 7, 1));
        assert!(mid > p.inflation[0].1 && mid < p.inflation[1].1);
        let far = p.inflation_at(SimTime::from_ymd(2060, 1, 1));
        assert!((far - p.inflation.last().unwrap().1).abs() < 1e-9);
    }

    #[test]
    fn quotes_stay_in_band_and_proposals_are_guarded() {
        let p = pack();
        let item = p.item("haircut", Tier::Standard).unwrap();
        let t = SimTime::from_ymd(2019, 3, 1);
        let expected = p.expected_minor(item, "pecherskyi", t);
        for i in 0..500 {
            let q = p.quote(item, "pecherskyi", t, &mut Rng::keyed(1, &[i]));
            assert!(p.check_proposed(item, "pecherskyi", t, q.minor).is_ok(), "quote {} vs {expected}", q.minor);
        }
        // A model that "remembers" a haircut costing ten times the market price is refused.
        assert!(p.check_proposed(item, "pecherskyi", t, (expected * 10.0) as i64).is_err());
        assert!(p.check_proposed(item, "pecherskyi", t, 0).is_err());
    }
}
