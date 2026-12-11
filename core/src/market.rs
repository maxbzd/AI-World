//! The market: who a customer buys from. Every business that sells the thing competes with the
//! "outside world" (supply from beyond the simulated businesses) on quality, price relative to the
//! going rate, reputation and distance. Customers are drawn in proportion to how attractive each
//! seller is, so a better and cheaper cafe wins more of the visitors but never all of them.

use crate::model::*;
use crate::pack::{Category, Pack};
use crate::rng::Rng;
use crate::world::{Business, Product, World};

#[derive(Clone, Debug, PartialEq)]
pub enum Pick {
    Business { id: BusinessId, product: u32, price_base_minor: i64, quality: f32 },
    Outside,
}

/// Attractiveness of one product (log scale): higher quality, a lower price against the reference
/// price for that quality, a good reputation and a short distance all raise it.
fn utility(pack: &Pack, b: &Business, p: &Product, cat: &Category, from_district: &str) -> f64 {
    let reference = pack.category_price_base_minor(cat, p.quality, &b.district).max(1.0);
    let ratio = (p.price_minor as f64 / reference).max(0.05);
    2.0 * (p.quality as f64 - 0.5) - 1.5 * libm::log(ratio) + (b.reputation as f64 - 50.0) / 60.0 - if b.district == from_district { 0.0 } else { 1.2 }
}

pub fn choose_seller(pack: &Pack, world: &World, from_city: &str, from_district: &str, leaf: &str, rng: &mut Rng) -> Pick {
    let Some(cat) = pack.category(leaf) else { return Pick::Outside };
    let mut cands: Vec<(BusinessId, u32, i64, f32, f64)> = Vec::new();
    for b in world.businesses.values().filter(|b| b.open && b.city == from_city) {
        for p in b.products.iter().filter(|p| p.category == leaf) {
            cands.push((b.id, p.id, p.price_minor, p.quality, libm::exp(utility(pack, b, p, cat, from_district))));
        }
    }
    if cands.is_empty() {
        return Pick::Outside;
    }
    // The outside world is one more seller of an average product at the going price next door.
    let mut weights = vec![1.0];
    weights.extend(cands.iter().map(|c| c.4));
    match rng.weighted(&weights) {
        0 => Pick::Outside,
        i => {
            let c = &cands[i - 1];
            Pick::Business { id: c.0, product: c.1, price_base_minor: c.2, quality: c.3 }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::time::SimTime;
    use std::collections::BTreeMap;
    use std::path::Path;

    fn pack_with_leaf() -> Pack {
        let mut p = Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
        if p.category("test_coffee").is_none() {
            p.taxonomy.push(Category {
                id: "test_coffee".into(),
                parent: String::new(),
                title: "Cup of coffee".into(),
                leaf: true,
                unit: "cup".into(),
                median_uah: 50.0,
                sigma: 0.3,
                cogs_ratio: 0.3,
                tradable: 0.2,
                quality_elasticity: 0.6,
                sold_by: vec!["food_venue".into()],
                keywords: vec!["coffee".into()],
                provenance: Provenance::Placeholder,
                source: String::new(),
                confidence: 0.1,
            });
        }
        p
    }

    fn cafe(id: BusinessId, price_ratio: f64, quality: f32, reputation: f32, district: &str, pack: &Pack) -> Business {
        let cat = pack.category("test_coffee").unwrap();
        let ref_price = pack.category_price_base_minor(cat, quality, district);
        Business {
            id,
            name: format!("Cafe {id}"),
            archetype: "food_venue".into(),
            pitch: String::new(),
            owner: 1,
            city: "kyiv".into(),
            district: district.into(),
            founded: SimTime(0),
            cash_minor: 0,
            fit: 0.5,
            target_staff: 4,
            wage_minor: 0,
            employees: BTreeMap::new(),
            stakes: BTreeMap::new(),
            reputation,
            marketing: 0.0,
            open: true,
            closed: None,
            revenue_last: 0,
            profit_last: 0,
            months_loss: 0,
            funding_ask: None,
            products: vec![Product { id: 1, name: "Coffee".into(), category: "test_coffee".into(), price_minor: (ref_price * price_ratio) as i64, quality }],
            sales_month: 0,
            float_pct: 0.0,
        }
    }

    fn shares(world: &World, pack: &Pack, from: &str) -> BTreeMap<String, f64> {
        let mut m: BTreeMap<String, f64> = BTreeMap::new();
        for i in 0..6000u64 {
            let k = match choose_seller(pack, world, "kyiv", from, "test_coffee", &mut Rng::keyed(3, &[i])) {
                Pick::Outside => "outside".to_string(),
                Pick::Business { id, .. } => format!("cafe{id}"),
            };
            *m.entry(k).or_default() += 1.0 / 6000.0;
        }
        m
    }

    #[test]
    fn no_sellers_means_the_outside_world() {
        let pack = pack_with_leaf();
        assert_eq!(choose_seller(&pack, &World::default(), "kyiv", "podilskyi", "test_coffee", &mut Rng::keyed(1, &[1])), Pick::Outside);
    }

    #[test]
    fn cheaper_better_closer_sellers_win_more_but_never_everything() {
        let pack = pack_with_leaf();
        let mut w = World::default();
        w.businesses.insert(1, cafe(1, 0.8, 0.7, 70.0, "podilskyi", &pack)); // cheap, good, reputable, near
        w.businesses.insert(2, cafe(2, 1.5, 0.4, 40.0, "podilskyi", &pack)); // dear and mediocre
        w.businesses.insert(3, cafe(3, 0.8, 0.7, 70.0, "desnianskyi", &pack)); // like 1 but far away
        let s = shares(&w, &pack, "podilskyi");
        assert!(s["cafe1"] > 2.0 * s["cafe2"], "{s:?}");
        assert!(s["cafe1"] > 2.0 * s["cafe3"], "distance matters: {s:?}");
        assert!(s["outside"] > 0.02, "the outside world keeps some customers: {s:?}");
        assert!(s["cafe1"] < 0.9);
    }

    #[test]
    fn closed_businesses_sell_nothing() {
        let pack = pack_with_leaf();
        let mut w = World::default();
        let mut c = cafe(1, 0.5, 0.9, 90.0, "podilskyi", &pack);
        c.open = false;
        w.businesses.insert(1, c);
        assert!((shares(&w, &pack, "podilskyi")["outside"] - 1.0).abs() < 1e-9);
    }
}
