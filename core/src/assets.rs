//! Things people own besides the flat they live in: other real estate and vehicles.
//!
//! Everything here is rules and arithmetic (code decides money, time, prices); the model only
//! says "buy a compact car" or "rent out my second flat". The numbers come from `assets.toml`
//! of the data pack; where the file is absent the built-in copy is used. Every figure there is
//! labelled with its provenance, and the per-city data (car prices, rents, taxes) replaces them.

use crate::model::Tier;
use crate::pack::Pack;
use crate::rng::Rng;
use crate::time::SimTime;
use serde::{Deserialize, Serialize};

/// Real estate other than the flat the person lives in.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Property {
    pub id: u32,
    /// flat | flat2 | house | dacha | land
    pub kind: String,
    pub city: String,
    pub district: String,
    pub area_m2: f32,
    pub bought_at: SimTime,
    /// What it cost (price plus fees), for gains and taxes.
    pub paid_minor: i64,
    pub value_minor: i64,
    /// The mortgage taken to buy it (a loan id), while it is being paid.
    #[serde(default)]
    pub loan: Option<u32>,
    /// Monthly rent asked from tenants; 0 = not let.
    #[serde(default)]
    pub rent_minor: i64,
    /// Months the flat stands empty before a tenant is found.
    #[serde(default)]
    pub vacant_months: u32,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Vehicle {
    pub id: u32,
    /// mini | compact | family | premium | van
    pub class: String,
    pub name: String,
    pub model_year: i32,
    /// Age in years when bought (0 for a new car).
    #[serde(default)]
    pub age_bought: f32,
    pub new_price_minor: i64,
    pub bought_at: SimTime,
    pub bought_new: bool,
    pub paid_minor: i64,
    pub value_minor: i64,
    pub km: u32,
    /// 0 (wreck) .. 1 (as new)
    pub condition: f32,
    /// Compulsory liability insurance in force.
    pub insured: bool,
    #[serde(default)]
    pub loan: Option<u32>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct VehicleClass {
    pub id: String,
    pub name: String,
    /// Price new in Kyiv, 2019, UAH.
    pub new_price: f64,
    pub fuel_l_per_100: f64,
    pub km_per_year: f64,
    pub service_year_frac: f64,
    pub seats: u32,
}

#[derive(Deserialize, Clone, Debug)]
pub struct PropertyKind {
    pub id: String,
    pub name: String,
    pub area_m2: f64,
    /// A catalog category whose standard price is the price in the average district; if empty `price` is used.
    #[serde(default)]
    pub price_item: String,
    #[serde(default)]
    pub price: f64,
    /// Gross rent per year as a share of the value (0 = cannot be let).
    pub rent_yield: f64,
    /// Upkeep and repairs per year, share of the value.
    pub upkeep_year: f64,
    /// Property tax per year, share of the value.
    pub tax_year: f64,
}

#[derive(Deserialize, Clone, Debug)]
pub struct AssetsCfg {
    pub provenance: String,
    pub fuel_price_per_litre: f64,
    pub insurance_year: f64,
    pub vehicle_tax_year_frac: f64,
    pub dep_first_year: f64,
    pub dep_later_year: f64,
    pub dep_floor: f64,
    pub accident_monthly: f64,
    pub breakdown_base_monthly: f64,
    pub vacancy_monthly: f64,
    pub rent_income_tax: f64,
    pub agent_fee_rent: f64,
    pub buy_fee: f64,
    pub sell_fee: f64,
    pub gains_tax: f64,
    pub gains_tax_years: f64,
    pub investor_max_ltv: f64,
    pub car_loan_apr: f64,
    pub car_loan_months: u32,
    pub car_loan_max_share: f64,
    #[serde(rename = "vehicle")]
    pub vehicles: Vec<VehicleClass>,
    #[serde(rename = "property")]
    pub properties: Vec<PropertyKind>,
}

const BUILTIN: &str = include_str!("../../data/world/kyiv-2019/assets.toml");

impl AssetsCfg {
    pub fn parse(s: &str) -> anyhow::Result<AssetsCfg> {
        Ok(toml::from_str(s)?)
    }
    pub fn builtin() -> AssetsCfg {
        Self::parse(BUILTIN).expect("built-in assets.toml parses")
    }
    pub fn builtin_text() -> &'static str {
        BUILTIN
    }
    pub fn vehicle(&self, class: &str) -> Option<&VehicleClass> {
        let q = class.trim().to_lowercase().replace([' ', '-'], "_");
        self.vehicles.iter().find(|v| v.id == q).or_else(|| {
            // The model may name it in its own words.
            let w = |s: &str| q.contains(s);
            let id = if w("van") || w("pickup") || w("truck") { "van" } else if w("lux") || w("premium") || w("bmw") || w("mercedes") || w("audi") { "premium" } else if w("suv") || w("family") || w("sedan") || w("cross") || w("wagon") { "family" } else if w("mini") || w("small") || w("city") || w("cheap") { "mini" } else if w("car") || w("compact") || w("hatch") || w("auto") { "compact" } else { return None };
            self.vehicles.iter().find(|v| v.id == id)
        })
    }
    pub fn property(&self, kind: &str) -> Option<&PropertyKind> {
        let q = kind.trim().to_lowercase().replace([' ', '-'], "_");
        self.properties.iter().find(|p| p.id == q).or_else(|| {
            let w = |s: &str| q.contains(s);
            let id = if w("dacha") || w("cottage") || w("country") { "dacha" } else if w("land") || w("plot") || w("lot") { "land" } else if w("house") || w("villa") || w("townhouse") { "house" } else if w("2") || w("two") || w("bigger") { "flat2" } else if w("flat") || w("apartment") || w("studio") { "flat" } else { return None };
            self.properties.iter().find(|p| p.id == id)
        })
    }
}

/// Value of a vehicle as a share of its price new: what it loses with age and kilometres, and with wear.
impl Vehicle {
    /// Age in years at `now`.
    pub fn age(&self, now: SimTime) -> f64 {
        self.age_bought as f64 + now.years_since(self.bought_at).max(0.0)
    }
}

pub fn value_factor(cfg: &AssetsCfg, age_years: f64, km: f64, km_per_year: f64, condition: f64) -> f64 {
    let age = age_years.max(0.0);
    let base = if age <= 1.0 {
        1.0 - cfg.dep_first_year * age
    } else {
        (1.0 - cfg.dep_first_year) * libm::pow(1.0 - cfg.dep_later_year, age - 1.0)
    };
    // Kilometres above what the age would predict cost extra, below it earn a bit.
    let expected = age * km_per_year;
    let km_adj = 1.0 - ((km - expected) / 100_000.0 * 0.10).clamp(-0.08, 0.25);
    let cond_adj = 0.7 + 0.3 * condition.clamp(0.0, 1.0);
    (base * km_adj * cond_adj).max(cfg.dep_floor * 0.6)
}

/// How a used car of `age` years is found on the market: (km, condition).
pub fn used_profile(cfg: &AssetsCfg, class: &VehicleClass, age: f64, rng: &mut Rng) -> (u32, f32) {
    let km = (class.km_per_year * age * rng.lognormal(1.0, 0.25)).round().max(2000.0) as u32;
    let cond = (0.92 - 0.035 * age + 0.08 * rng.normal()).clamp(0.3, 0.97) as f32;
    let _ = cfg;
    (km, cond)
}

/// Price level of cars in `city` compared with Kyiv: cars are traded worldwide, so mostly the
/// tradable price level of the country, with import duties (not modelled) pulling some higher.
pub fn car_price_level(pack: &Pack, city: &str) -> f64 {
    pack.city_price_factor(city, 0.95)
}

/// Price of real estate in `city` compared with Kyiv.
pub fn home_price_level(pack: &Pack, city: &str) -> f64 {
    pack.city_rent_level(city)
}

/// A loan tier for the car or flat: nothing extra here; the bank module decides.
pub fn tier_of(_class: &str) -> Tier {
    Tier::Standard
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builtin_parses_and_names_are_unique() {
        let c = AssetsCfg::builtin();
        assert!(c.vehicles.len() >= 5 && c.properties.len() >= 5);
        let mut ids: Vec<_> = c.vehicles.iter().map(|v| v.id.clone()).collect();
        ids.sort();
        ids.dedup();
        assert_eq!(ids.len(), c.vehicles.len());
        assert!(c.vehicle("my little city car").is_some());
        assert!(c.property("a country house").is_some());
        assert!(c.property("flat").is_some());
    }

    #[test]
    fn cars_lose_value_with_age_wear_and_kilometres() {
        let c = AssetsCfg::builtin();
        let v = |age, km, cond| value_factor(&c, age, km, 12_000.0, cond);
        assert!((v(0.0, 0.0, 1.0) - 1.0).abs() < 1e-9);
        assert!(v(1.0, 12_000.0, 1.0) < v(0.5, 6_000.0, 1.0));
        assert!(v(5.0, 60_000.0, 0.9) < v(2.0, 24_000.0, 0.9));
        assert!(v(5.0, 60_000.0, 0.5) < v(5.0, 60_000.0, 0.9), "wear costs value");
        assert!(v(5.0, 200_000.0, 0.9) < v(5.0, 60_000.0, 0.9), "more kilometres cost value");
        assert!(v(40.0, 600_000.0, 0.3) > 0.0, "never worth nothing");
    }
}
