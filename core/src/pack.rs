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
    /// The city the founding population lives in (an id from migration.toml).
    #[serde(default = "default_home")]
    pub home_city: String,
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

/// One node of the taxonomy of everything that can be sold. Groups (`leaf = false`) only organise;
/// leaves carry a reference price, so any product a resident invents is priced by the leaf it
/// belongs to, adjusted for its quality, the district and the year.
#[derive(Deserialize, Clone, Debug)]
pub struct Category {
    pub id: String,
    pub parent: String,
    pub title: String,
    pub leaf: bool,
    pub unit: String,
    pub median_uah: f64,
    pub sigma: f64,
    pub cogs_ratio: f64,
    pub tradable: f64,
    pub quality_elasticity: f64,
    pub sold_by: Vec<String>,
    pub keywords: Vec<String>,
    pub provenance: Provenance,
    pub source: String,
    pub confidence: f32,
}

// ---- countries, cities, borders ----------------------------------------------------------------

#[derive(Deserialize, Clone, Debug)]
pub struct Country {
    pub id: String,
    pub name: String,
    pub currency: String,
    pub languages: Vec<String>,
    /// Local services and housing relative to Kyiv 2019.
    pub price_level: f64,
    pub tradable_price_level: f64,
    pub wage_level: f64,
    #[serde(default)]
    pub source: String,
}

#[derive(Deserialize, Clone, Debug)]
pub struct CityCfg {
    pub id: String,
    pub name: String,
    pub country: String,
    pub rent_level: f64,
    #[serde(default)]
    pub population_millions: f64,
    #[serde(default)]
    pub districts: Vec<String>,
}

/// A city where part of the founding population lives (start_cities.toml, shared by every pack).
#[derive(Deserialize, Clone, Debug)]
pub struct StartCity {
    pub city: String,
    pub share: f64,
    pub citizenship: String,
    pub homeowner_share: f64,
    #[serde(default)]
    pub currency: String,
    pub languages: BTreeMap<String, [f64; 2]>,
    pub female: Vec<String>,
    pub male: Vec<String>,
    pub surname: Vec<String>,
    /// First names given to children born in the world (2019 newborn lists); empty = the adult lists.
    #[serde(default)]
    pub born_female: Vec<String>,
    #[serde(default)]
    pub born_male: Vec<String>,
}

#[derive(Deserialize)]
struct StartCitiesFile {
    #[serde(default)]
    start: Vec<StartCity>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Fx {
    pub currency: String,
    pub year: i32,
    pub uah_per_unit: f64,
}

#[derive(Deserialize, Clone, Debug)]
pub struct Route {
    pub from: String,
    pub to: String,
    pub mode: String,
    pub hours: f64,
    pub price_uah_2019: f64,
}

/// Entry and stay rules for citizens of `from` in country `to`, in force between two dates.
#[derive(Deserialize, Clone, Debug)]
pub struct VisaRule {
    pub from: String,
    pub to: String,
    pub start: String,
    pub end: String,
    /// visa_free | visa_required | evisa | closed
    pub entry: String,
    #[serde(default)]
    pub stay_days: u32,
    #[serde(default)]
    pub work_allowed: bool,
    #[serde(default)]
    pub visa_fee_uah: f64,
    #[serde(default)]
    pub visa_processing_days: u32,
    #[serde(default = "one")]
    pub visa_base_success: f64,
    #[serde(default)]
    pub notes: String,
    #[serde(skip)]
    pub start_t: SimTime,
    #[serde(skip)]
    pub end_t: SimTime,
}

fn one() -> f64 {
    1.0
}

fn default_home() -> String {
    "kyiv".to_string()
}

/// A route to live (and perhaps work) in a country for longer.
#[derive(Deserialize, Clone, Debug)]
pub struct ResidencePath {
    pub id: String,
    pub to: String,
    pub from_countries: Vec<String>,
    /// work_permit | student | family | investor | asylum | temporary_protection | citizenship
    pub kind: String,
    pub start: String,
    pub end: String,
    #[serde(default)]
    pub needs_job_offer: bool,
    #[serde(default)]
    pub min_savings_uah: f64,
    #[serde(default)]
    pub needs_languages: BTreeMap<String, f64>,
    #[serde(default)]
    pub min_skill: f64,
    #[serde(default)]
    pub fee_uah: f64,
    #[serde(default)]
    pub processing_months: f64,
    #[serde(default = "one")]
    pub base_success: f64,
    #[serde(default)]
    pub years_to_permanent: f64,
    #[serde(default)]
    pub years_to_citizenship: f64,
    #[serde(default = "yes_b")]
    pub allows_work: bool,
    #[serde(default)]
    pub notes: String,
    #[serde(skip)]
    pub start_t: SimTime,
    #[serde(skip)]
    pub end_t: SimTime,
}

fn yes_b() -> bool {
    true
}

#[derive(Deserialize, Default)]
struct MigrationFile {
    #[serde(default)]
    country: Vec<Country>,
    #[serde(default)]
    city: Vec<CityCfg>,
    #[serde(default)]
    fx: Vec<Fx>,
    #[serde(default)]
    route: Vec<Route>,
    #[serde(default)]
    visa_rule: Vec<VisaRule>,
    #[serde(default)]
    residence_path: Vec<ResidencePath>,
}

/// The wider world: other countries and cities, how to get there, and the law about staying.
#[derive(Clone, Debug, Default)]
pub struct Migration {
    pub countries: Vec<Country>,
    pub cities: Vec<CityCfg>,
    pub fx: Vec<Fx>,
    pub routes: Vec<Route>,
    pub visa_rules: Vec<VisaRule>,
    pub paths: Vec<ResidencePath>,
}

#[derive(Deserialize)]
struct TaxonomyFile {
    category: Vec<Category>,
}

/// Something every resident buys now and then regardless of what a model decides: it flows to
/// local businesses by the same choice rule as any purchase.
#[derive(Deserialize, Clone, Debug)]
pub struct Routine {
    /// Free text, classified into a taxonomy leaf when the pack loads ("restaurant meal").
    pub query: String,
    pub visits_budget: f64,
    pub visits_standard: f64,
    pub visits_premium: f64,
}

#[derive(Deserialize)]
struct ConsumptionFile {
    routine: Vec<Routine>,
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
    /// Optional: absent in a minimal pack.
    pub taxonomy: Vec<Category>,
    pub routines: Vec<Routine>,
    /// For each routine, the taxonomy leaf its query classified into (resolved at load).
    pub routine_leaves: Vec<Option<String>>,
    /// Optional: absent means a single-city, single-country world.
    pub migration: Migration,
    /// Other cities where the founding population lives besides the home city.
    pub start_cities: Vec<StartCity>,
    pub city_catalog: BTreeMap<String, crate::city_catalog::CityCatalog>,
    /// Ownership rules: vehicles and real estate. Absent file means the built-in copy.
    pub assets: crate::assets::AssetsCfg,
    pub inflation: Vec<(i32, f64)>,
    pub hash: u64,
    // A projection of the opened world, never included in the immutable package hash.
    pub(crate) transit: Option<crate::transit::State>,
}

/// A product a business is created with or adds: priced in base-year kopiykas for its district.
#[derive(Clone, Debug)]
pub struct NewProduct {
    pub name: String,
    pub category: String,
    pub price_minor: i64,
    pub quality: f32,
}

/// Words too common in product names to tell one product from another.
const GENERIC_WORDS: [&str; 14] = ["service", "services", "product", "products", "item", "items", "goods", "set", "kit", "per", "and", "for", "the", "month"];

fn normalize(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut space = true;
    for c in s.chars() {
        if c.is_alphanumeric() {
            out.extend(c.to_lowercase());
            space = false;
        } else if !space {
            out.push(' ');
            space = true;
        }
    }
    out.trim_end().to_string()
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
        let read_opt = |name: &str| -> Result<Option<String>> {
            let p = dir.join(name);
            if p.exists() { Ok(Some(std::fs::read_to_string(&p).with_context(|| format!("reading {}", p.display()))?.replace('\r', ""))) } else { Ok(None) }
        };
        let tax_s = read_opt("taxonomy.toml")?;
        // The wider-world file lives one level up (shared by every city pack) or beside the pack.
        let mig_s = match read_opt("migration.toml")? {
            Some(s) => Some(s),
            None => match dir.parent() {
                Some(par) if par.join("migration.toml").exists() => Some(std::fs::read_to_string(par.join("migration.toml"))?.replace('\r', "")),
                _ => None,
            },
        };
        let start_s = match read_opt("start_cities.toml")? {
            Some(s) => Some(s),
            None => match dir.parent() {
                Some(par) if par.join("start_cities.toml").exists() => Some(std::fs::read_to_string(par.join("start_cities.toml"))?.replace('\r', "")),
                _ => None,
            },
        };
        let cons_s = read_opt("consumption.toml")?;
        let assets_s = read_opt("assets.toml")?;
        let world: WorldFile = toml::from_str(&world_s).context("parsing world.toml")?;
        let catalog: CatalogFile = toml::from_str(&cat_s).context("parsing catalog.toml")?;
        let profs: ProfFile = toml::from_str(&prof_s).context("parsing professions.toml")?;
        let biz: BusinessFile = toml::from_str(&biz_s).context("parsing business.toml")?;
        let taxonomy: Vec<Category> = match &tax_s {
            Some(t) => toml::from_str::<TaxonomyFile>(t).context("parsing taxonomy.toml")?.category,
            None => vec![],
        };
        let routines: Vec<Routine> = match &cons_s {
            Some(t) => toml::from_str::<ConsumptionFile>(t).context("parsing consumption.toml")?.routine,
            None => vec![],
        };
        let migration = match &mig_s {
            Some(t) => {
                let f: MigrationFile = toml::from_str(t).context("parsing migration.toml")?;
                let mut m = Migration { countries: f.country, cities: f.city, fx: f.fx, routes: f.route, visa_rules: f.visa_rule, paths: f.residence_path };
                for r in &mut m.visa_rules {
                    r.start_t = SimTime::parse(&r.start).with_context(|| format!("bad visa rule date '{}'", r.start))?;
                    r.end_t = SimTime::parse(&r.end).with_context(|| format!("bad visa rule date '{}'", r.end))?;
                }
                for r in &mut m.paths {
                    r.start_t = SimTime::parse(&r.start).with_context(|| format!("bad path date '{}'", r.start))?;
                    r.end_t = SimTime::parse(&r.end).with_context(|| format!("bad path date '{}'", r.end))?;
                }
                m
            }
            None => Migration::default(),
        };
        let start_cities: Vec<StartCity> = match &start_s {
            Some(t) => toml::from_str::<StartCitiesFile>(t).context("parsing start_cities.toml")?.start,
            None => vec![],
        };
        let assets = match &assets_s {
            Some(t) => crate::assets::AssetsCfg::parse(t).context("parsing assets.toml")?,
            None => crate::assets::AssetsCfg::builtin(),
        };
        let mut hash_src = format!("{world_s}\u{0}{cat_s}\u{0}{prof_s}\u{0}{biz_s}\u{0}{}\u{0}{}\u{0}{}", tax_s.as_deref().unwrap_or(""), cons_s.as_deref().unwrap_or(""), mig_s.as_deref().unwrap_or(""));
        if let Some(a) = &assets_s {
            hash_src.push('\u{0}');
            hash_src.push_str(a);
        }
        if let Some(s) = &start_s {
            hash_src.push('\u{0}');
            hash_src.push_str(s);
        }
        let city_catalog = match read_opt("city_catalog.json")? {
            Some(text) => {
                hash_src.push_str("\0city_catalog.json\0");
                hash_src.push_str(&text);
                serde_json::from_str(&text).context("parsing city_catalog.json")?
            }
            None => BTreeMap::new(),
        };
        let hash = fnv1a(hash_src.as_bytes());

        let start = SimTime::parse(&world.start).with_context(|| format!("bad start date '{}'", world.start))?;
        let mut inflation = Vec::new();
        for (k, v) in &world.inflation {
            inflation.push((k.parse::<i32>().with_context(|| format!("bad inflation year '{k}'"))?, *v));
        }
        inflation.sort_by_key(|(y, _)| *y);

        let mut pack = Pack { world, start, items: catalog.item, professions: profs.profession, social: biz.social, archetypes: biz.archetype, taxonomy, routines, routine_leaves: vec![], migration, start_cities, city_catalog, assets, inflation, hash, transit: None };
        pack.validate()?;
        pack.validate_catalog()?;
        pack.routine_leaves = pack.routines.iter().map(|r| pack.classify(&r.query).map(|c| c.id.clone())).collect();
        Ok(pack)
    }

    fn validate(&self) -> Result<()> {
        if self.world.district.is_empty() {
            bail!("pack has no districts");
        }
        let share: f64 = self.start_cities.iter().map(|s| s.share).sum();
        if share >= 1.0 {
            bail!("start_cities.toml: shares add up to {share}, the home city must keep a part");
        }
        for s in &self.start_cities {
            if self.city(&s.city).is_none() {
                bail!("start_cities.toml: city '{}' is not in migration.toml", s.city);
            }
            if s.female.is_empty() || s.male.is_empty() || s.surname.is_empty() {
                bail!("start_cities.toml: city '{}' needs name lists", s.city);
            }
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
        let mut ids = std::collections::BTreeSet::new();
        for c in &self.taxonomy {
            if !ids.insert(c.id.as_str()) {
                bail!("taxonomy: duplicate id {}", c.id);
            }
        }
        for c in &self.taxonomy {
            if !c.parent.is_empty() && !ids.contains(c.parent.as_str()) {
                bail!("taxonomy: {} has unknown parent {}", c.id, c.parent);
            }
            if c.leaf && c.median_uah <= 0.0 {
                bail!("taxonomy: leaf {} needs a positive median_uah", c.id);
            }
            for a in &c.sold_by {
                if !self.archetypes.iter().any(|x| &x.id == a) {
                    bail!("taxonomy: {} is sold by unknown archetype {a}", c.id);
                }
            }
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

    pub fn category(&self, id: &str) -> Option<&Category> {
        self.taxonomy.iter().find(|c| c.id == id)
    }

    /// The taxonomy leaf that best matches a free-text name ("LED bulb", "thermometer", "espresso").
    /// Word-based, so it needs no model; a leaf must score at least 3 to count.
    pub fn classify(&self, text: &str) -> Option<&Category> {
        let q = normalize(text);
        if q.is_empty() {
            return None;
        }
        let padded = format!(" {q} ");
        let words: std::collections::BTreeSet<&str> = q.split(' ').collect();
        let mut best: Option<(&Category, i32)> = None;
        for c in self.taxonomy.iter().filter(|c| c.leaf) {
            let mut score = 0;
            let id_n = normalize(&c.id);
            if id_n == q {
                score += 100;
            }
            for k in &c.keywords {
                let kn = normalize(k);
                if kn.is_empty() {
                    continue;
                }
                if q == kn {
                    score += 10;
                } else if padded.contains(&format!(" {kn} ")) {
                    score += 4 * kn.split(' ').count() as i32;
                }
            }
            for w in normalize(&c.title).split(' ').chain(id_n.split(' ')) {
                // Words like "service" or "set" appear in hundreds of titles and say nothing about what the thing is.
                if w.len() > 2 && words.contains(w) && !GENERIC_WORDS.contains(&w) {
                    score += 1;
                }
            }
            if score >= 3 && best.is_none_or(|(b, s)| score > s || (score == s && c.id.len() < b.id.len())) {
                best = Some((c, score));
            }
        }
        best.map(|(c, _)| c)
    }

    /// Typical price in kopiykas, base-year money, of one unit of a leaf at a given quality (0..1,
    /// 0.5 = standard) in a district. Tradable goods follow world prices, services follow local ones.
    pub fn category_price_base_minor(&self, cat: &Category, quality: f32, district: &str) -> f64 {
        let q = (quality.clamp(0.05, 1.0) / 0.5) as f64;
        let local = self.world.district.iter().find(|d| d.id == district).map(|d| d.price_index).unwrap_or(1.0);
        let idx = cat.tradable + (1.0 - cat.tradable) * local;
        cat.median_uah * 100.0 * libm::pow(q, cat.quality_elasticity) * idx
    }

    /// What a new business of this kind sells on opening: a handful of the leaves its kind typically
    /// sells, at market prices.
    pub fn default_offerings(&self, archetype: &str, district: &str, rng: &mut crate::rng::Rng) -> Vec<NewProduct> {
        let mut leaves: Vec<&Category> = self.taxonomy.iter().filter(|c| c.leaf && c.sold_by.iter().any(|a| a == archetype)).collect();
        // Small and older city packs may have no lessons or studio services.
        // Such teams can still offer an hour of one-to-one professional advice
        // when the local catalog has a price for that service.
        if leaves.is_empty() && matches!(archetype, "education" | "creative_studio") {
            if let Some(hour) = self.category("consulting_hour").filter(|c| c.leaf) {
                leaves.push(hour);
            }
        }
        // A neighbourhood shop stocks what a neighbourhood buys every week, not laptops and vape liquid.
        if archetype == "retail_shop" {
            const EVERYDAY: [&str; 11] = ["grocery_staples", "produce", "dairy_eggs", "bakery_bread", "drinks_packaged", "household_chemicals_paper", "batteries_power", "school_supplies", "cosmetics", "ready_frozen_food", "meat_fish"];
            let everyday: Vec<&Category> = leaves.iter().copied().filter(|c| EVERYDAY.contains(&c.parent.as_str())).collect();
            if everyday.len() >= 5 {
                leaves = everyday;
            }
        }
        // Deterministic shuffle, then take a few.
        for i in (1..leaves.len()).rev() {
            let j = rng.range(0, i as i64 + 1) as usize;
            leaves.swap(i, j);
        }
        leaves
            .into_iter()
            .take(5)
            .map(|c| {
                let quality = (0.5 + 0.1 * rng.normal()).clamp(0.2, 0.9) as f32;
                let price = self.category_price_base_minor(c, quality, district) * rng.lognormal(1.0, 0.08);
                NewProduct { name: c.title.clone(), category: c.id.clone(), price_minor: price.round().max(1.0) as i64, quality }
            })
            .collect()
    }

    pub fn country(&self, id: &str) -> Option<&Country> {
        self.migration.countries.iter().find(|c| c.id == id)
    }

    pub fn city(&self, id: &str) -> Option<&CityCfg> {
        self.migration.cities.iter().find(|c| c.id == id)
    }

    /// The country a city is in; Kyiv (the pack's home city) is Ukraine even without a migration file.
    pub fn country_of_city(&self, city: &str) -> &str {
        self.city(city).map(|c| c.country.as_str()).unwrap_or("UA")
    }

    /// The rule in force on `t` for a citizen of `from` entering `to` (the latest-starting wins).
    pub fn visa_rule(&self, from: &str, to: &str, t: SimTime) -> Option<&VisaRule> {
        self.migration.visa_rules.iter().filter(|r| r.from == from && r.to == to && r.start_t <= t && t <= r.end_t).max_by_key(|r| r.start_t)
    }

    /// Residence routes open to a citizen of `from` in country `to` on `t`.
    pub fn residence_paths(&self, from: &str, to: &str, t: SimTime) -> Vec<&ResidencePath> {
        self.migration
            .paths
            .iter()
            .filter(|p| p.to == to && p.start_t <= t && t <= p.end_t && p.from_countries.iter().any(|c| c == from || c == "*"))
            .collect()
    }

    pub fn route(&self, a: &str, b: &str) -> Option<&Route> {
        self.migration.routes.iter().find(|r| (r.from == a && r.to == b) || (r.from == b && r.to == a))
    }

    /// How prices in `city` compare with Kyiv for something that is `tradable` (0..1) on the world market.
    pub fn city_price_factor(&self, city: &str, tradable: f64) -> f64 {
        let Some(c) = self.city(city) else { return 1.0 };
        let Some(k) = self.country(&c.country) else { return 1.0 };
        tradable * k.tradable_price_level + (1.0 - tradable) * k.price_level
    }

    pub fn city_wage_level(&self, city: &str) -> f64 {
        self.city(city).and_then(|c| self.country(&c.country)).map(|k| k.wage_level).unwrap_or(1.0)
    }

    pub fn city_rent_level(&self, city: &str) -> f64 {
        self.city(city).map(|c| c.rent_level).unwrap_or(1.0)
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
