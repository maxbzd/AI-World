//! Compact, versioned inputs compiled by scripts/city_catalog.py. All amounts
//! use base-year UAH. Missing observations retain the pack's country model.
use crate::model::{PriceInfo, Provenance, Tier};
use crate::pack::{Item, Pack, Profession};
use crate::rng::Rng;
use crate::time::SimTime;
use anyhow::{Result, ensure};
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Deserialize)]
pub struct Observation {
    pub uah: f64,
    pub confidence: f32,
    pub sources: Vec<String>,
    pub scope: Option<String>,
}

#[derive(Deserialize)]
pub struct CityCatalog {
    pub prices: BTreeMap<String, Observation>,
    pub wages: BTreeMap<String, Observation>,
    pub districts: BTreeMap<String, u32>,
}

impl Pack {
    pub(crate) fn validate_catalog(&self) -> Result<()> {
        for (id, c) in &self.city_catalog {
            let city = self
                .city(id)
                .ok_or_else(|| anyhow::anyhow!("unknown catalog city {id}"))?;
            ensure!(
                c.districts.is_empty()
                    || (c.districts.len() == city.districts.len()
                        && city
                            .districts
                            .iter()
                            .all(|key| c.districts.get(key).is_some_and(|n| *n > 0))),
                "{id}: incomplete district population"
            );
            for (key, obs) in c.wages.iter().chain(&c.prices) {
                ensure!(
                    obs.uah.is_finite()
                        && obs.uah > 0.
                        && obs.uah < 1e9
                        && (0.5..=1.).contains(&obs.confidence)
                        && !obs.sources.is_empty(),
                    "{id}: invalid catalog observation for {key}"
                );
            }
            for (job, obs) in &c.wages {
                ensure!(
                    self.profession(job).is_some_and(|p| p.hireable)
                        && matches!(obs.scope.as_deref(), Some("city" | "region" | "proxy")),
                    "{id}: invalid wage for {job}"
                );
            }
            for key in c.prices.keys() {
                ensure!(
                    self.item(key, Tier::Standard)
                        .is_some_and(|i| i.median > 0.),
                    "{id}: missing standard item {key}"
                );
            }
        }
        Ok(())
    }

    pub fn local_wage(&self, city: &str, job: &Profession) -> f64 {
        self.city_catalog
            .get(city)
            .and_then(|c| c.wages.get(&job.id))
            .map(|v| v.uah)
            .unwrap_or_else(|| job.wage_median * self.city_wage_level(city))
    }

    /// Apply one local price adjustment. Preserve the tier spread, price
    /// dispersion and inflation already sampled by quote().
    pub fn local_quote(
        &self,
        city: &str,
        item: &Item,
        district: &str,
        at: SimTime,
        rng: &mut Rng,
        fallback: f64,
    ) -> PriceInfo {
        let mut q = self.quote(item, district, at, rng);
        let factor = match self
            .city_catalog
            .get(city)
            .and_then(|c| c.prices.get(&item.category))
        {
            Some(obs) => {
                q.provenance = q.provenance.worst(Provenance::Derived);
                q.confidence = q.confidence.min(obs.confidence);
                obs.uah
                    / self
                        .item(&item.category, Tier::Standard)
                        .expect("validated category")
                        .median
            }
            None => fallback,
        };
        q.minor = (q.minor as f64 * factor).round().max(1.) as i64;
        q
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;

    #[test]
    fn localized_prices_use_one_conversion_and_keep_unobserved_categories() {
        let mut p =
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
                .unwrap();
        let gym = p.item("gym_membership_month", Tier::Standard).unwrap();
        let run = |city| p.local_quote(city, gym, "mitte", p.start, &mut Rng::keyed(19, &[1]), 4.);
        let raw = p.quote(gym, "mitte", p.start, &mut Rng::keyed(19, &[1]));
        assert_eq!(
            run("berlin").minor,
            (raw.minor as f64 * 1232.55 / gym.median).round() as i64
        );
        assert_eq!(run("unknown").minor, raw.minor * 4);
        let developer = p.profession("software_developer").unwrap();
        assert_eq!(
            p.local_wage("tokyo", developer),
            p.city_catalog["tokyo"].wages["software_developer"].uah
        );
        assert_eq!(p.local_wage("unknown", developer), developer.wage_median);
        p.city_catalog
            .get_mut("berlin")
            .unwrap()
            .districts
            .remove("mitte");
        assert!(p.validate_catalog().is_err());
    }
}
