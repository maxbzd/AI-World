//! The world pack: everything that describes a place and a year, as data files, not code.
//! Swap the folder to get a different city or era. The pack is hashed and the hash is stored in
//! the world, so a world can never silently run on different data than it was born with.

use crate::model::*;
use crate::rng::fnv1a;
use crate::time::SimTime;
use anyhow::{Context, Result, bail};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::path::Path;

#[derive(Deserialize, Clone, Debug)]
pub struct District {
    pub id: String,
    pub name: String,
    pub weight: f64,
    /// Price level relative to the city average.
    pub price_index: f64,
}

#[derive(Deserialize, Clone, Debug)]
pub struct AgeBand {
    pub min: u32,
    pub max: u32,
    pub weight: f64,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Demographics {
    pub age_bands: Vec<AgeBand>,
    pub female_share: f64,
    pub homeowner_share: f64,
    /// Gompertz mortality: annual hazard = a * exp(b * age).
    pub mortality_a: f64,
    pub mortality_b: f64,
    /// Net pay as a share of gross.
    pub net_wage_ratio: f64,
    pub savings_months_median: f64,
    pub savings_months_sigma: f64,
    /// Monthly wage (UAH, base year) at which a resident lives at the standard / premium tier.
    pub standard_wage_uah: f64,
    pub premium_wage_uah: f64,
    pub provenance: Provenance,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Labor {
    pub find_rate_per_hour: f64,
    pub provenance: Provenance,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Names {
    pub female: Vec<String>,
    pub male: Vec<String>,
    pub surname: Vec<String>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct WorldFile {
    pub name: String,
    /// "YYYY-MM-DD"
    pub start: String,
    pub currency: String,
    pub district: Vec<District>,
    pub demographics: Demographics,
    pub labor: Labor,
    pub names: Names,
    /// Price level on 1 January of each year, base year = 1.0.
    pub inflation: BTreeMap<String, f64>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Item {
    pub category: String,
    pub tier: Tier,
    pub unit: String,
    /// Median price in major units (UAH), base year, city average.
    pub median: f64,
    /// Log-normal spread of the price.
    pub sigma: f64,
    pub provenance: Provenance,
    pub source: String,
    pub confidence: f32,
    #[serde(default = "default_minutes")]
    pub minutes: i64,
    /// Purchase is kept as an owned item.
    #[serde(default)]
    pub owned: bool,
    /// Days the purchase stays active (subscriptions). 0 = forever.
    #[serde(default)]
    pub valid_days: i64,
    /// Chance that something goes wrong, and the health it costs.
    #[serde(default)]
    pub risk: f64,
    #[serde(default)]
    pub risk_health_loss: f32,
    /// Stat changes on success, by stat name.
    #[serde(default)]
    pub effects: BTreeMap<String, f32>,
}

fn default_minutes() -> i64 {
    60
}

#[derive(Deserialize, Clone, Debug)]
pub struct Profession {
    pub id: String,
    pub title: String,
    pub weight: f64,
    pub min_age: u32,
    pub max_age: u32,
    /// Median gross monthly wage in major units, base year.
    pub wage_median: f64,
    pub wage_sigma: f64,
    #[serde(default = "yes")]
    pub hireable: bool,
    pub provenance: Provenance,
}

fn yes() -> bool {
    true
}

#[derive(Deserialize, Clone, Debug)]
pub struct SocialCfg {
    pub sponsorship_min_followers: u32,
    pub sponsorship_uah_per_follower_month: f64,
    pub reach_floor: f64,
    pub reach_exponent: f64,
    pub appeal_sigma: f64,
    pub viral_chance: f64,
    pub viral_multiplier: f64,
    pub audience_cap: f64,
    pub max_messages_per_day: u32,
    pub max_posts_per_day: u32,
    pub business_tax_rate: f64,
    pub dividend_share: f64,
    pub provenance: Provenance,
}

/// A kind of business. Residents describe businesses in free text; the closest archetype supplies
/// the numbers (demand, costs, staffing, survival), so outcomes come from data, not from a model.
#[derive(Deserialize, Clone, Debug)]
pub struct Archetype {
    pub id: String,
    pub title: String,
    pub startup_capital_uah: f64,
    pub min_capital_uah: f64,
    pub fixed_costs_uah: f64,
    pub revenue_median_uah: f64,
    pub revenue_sigma: f64,
    pub cogs_ratio: f64,
    pub revenue_per_staff_uah: f64,
    pub maturity_months: f64,
    pub monthly_failure_hazard: f64,
    pub skill_weight: f64,
    pub wage_uah: f64,
    pub target_staff: u32,
    pub provenance: Provenance,
}

#[derive(Deserialize)]
struct BusinessFile {
    social: SocialCfg,
    archetype: Vec<Archetype>,
}

#[derive(Deserialize)]
struct CatalogFile {
    item: Vec<Item>,
}

#[derive(Deserialize)]
struct ProfFile {
    profession: Vec<Profession>,
}

pub struct Pack {
    pub world: WorldFile,
    pub start: SimTime,
    pub items: Vec<Item>,
    pub professions: Vec<Profession>,
    pub social: SocialCfg,
    pub archetypes: Vec<Archetype>,
    pub inflation: Vec<(i32, f64)>,
    pub hash: u64,
}

pub fn uah_to_minor(uah: f64) -> i64 {
    (uah * 100.0).round() as i64
}

impl Pack {
    pub fn load(dir: &Path) -> Result<Pack> {
        let read = |name: &str| -> Result<String> {
            let p = dir.join(name);
            let s = std::fs::read_to_string(&p).with_context(|| format!("reading {}", p.display()))?;
            // Windows checkouts may convert line endings; the hash must not depend on them.
            Ok(s.replace('\r', ""))
        };
        let world_s = read("world.toml")?;
        let cat_s = read("catalog.toml")?;
        let prof_s = read("professions.toml")?;
        let biz_s = read("business.toml")?;
        let world: WorldFile = toml::from_str(&world_s).context("parsing world.toml")?;
        let catalog: CatalogFile = toml::from_str(&cat_s).context("parsing catalog.toml")?;
        let profs: ProfFile = toml::from_str(&prof_s).context("parsing professions.toml")?;
        let biz: BusinessFile = toml::from_str(&biz_s).context("parsing business.toml")?;
        let hash = fnv1a(format!("{world_s}\u{0}{cat_s}\u{0}{prof_s}\u{0}{biz_s}").as_bytes());

        let start = SimTime::parse(&world.start).with_context(|| format!("bad start date '{}'", world.start))?;
        let mut inflation = Vec::new();
        for (k, v) in &world.inflation {
            inflation.push((k.parse::<i32>().with_context(|| format!("bad inflation year '{k}'"))?, *v));
        }
        inflation.sort_by_key(|(y, _)| *y);

        let pack = Pack { world, start, items: catalog.item, professions: profs.profession, social: biz.social, archetypes: biz.archetype, inflation, hash };
        pack.validate()?;
        Ok(pack)
    }

    fn validate(&self) -> Result<()> {
        if self.world.district.is_empty() {
            bail!("pack has no districts");
        }
        if self.inflation.is_empty() {
            bail!("pack has no inflation table");
        }
        if self.professions.is_empty() {
            bail!("pack has no professions");
        }
        let mut seen = std::collections::BTreeSet::new();
        for it in &self.items {
            if !seen.insert((it.category.clone(), it.tier)) {
                bail!("duplicate catalog entry {}/{:?}", it.category, it.tier);
            }
            if it.median <= 0.0 || it.sigma <= 0.0 {
                bail!("catalog entry {}/{:?} needs positive median and sigma", it.category, it.tier);
            }
            for stat in it.effects.keys() {
                if Stat::parse(stat).is_none() {
                    bail!("catalog entry {} has unknown stat '{stat}'", it.category);
                }
            }
        }
        if self.archetypes.is_empty() || !self.archetypes.iter().any(|a| a.id == "other") {
            bail!("business.toml must define archetypes, including 'other'");
        }
        if !self.world.demographics.age_bands.iter().all(|b| b.min <= b.max && b.weight >= 0.0) {
            bail!("bad age bands");
        }
        Ok(())
    }

    pub fn district(&self, id_or_name: &str) -> Option<&District> {
        let q = id_or_name.trim().to_lowercase();
        self.world.district.iter().find(|d| d.id.to_lowercase() == q || d.name.to_lowercase() == q)
    }

    pub fn archetype(&self, id: &str) -> Option<&Archetype> {
        let q = id.trim().to_lowercase().replace([' ', '-'], "_");
        self.archetypes.iter().find(|a| a.id == q)
    }

    pub fn profession(&self, id: &str) -> Option<&Profession> {
        self.professions.iter().find(|p| p.id == id)
    }

    /// Counts of catalog and profession entries by provenance, to show how much is still estimated.
    pub fn provenance_counts(&self) -> BTreeMap<&'static str, usize> {
        let mut m = BTreeMap::new();
        let mut add = |p: Provenance| {
            let k = match p {
                Provenance::Real => "real",
                Provenance::Derived => "derived",
                Provenance::LlmProposed => "llm_proposed",
                Provenance::Placeholder => "placeholder",
            };
            *m.entry(k).or_insert(0) += 1;
        };
        for i in &self.items {
            add(i.provenance);
        }
        for p in &self.professions {
            add(p.provenance);
        }
        for a in &self.archetypes {
            add(a.provenance);
        }
        m
    }
}
