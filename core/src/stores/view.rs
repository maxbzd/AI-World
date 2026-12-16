//! Public projection plus an explicitly selected operator's controls.
//! No bidder ID, save paths, receipts, buyer balances or private histories.
use super::*;
use crate::pack::Pack;

pub(super) fn tangible(pack: &Pack, p: &Product) -> bool {
    pack.category(&p.category)
        .is_some_and(|c| c.leaf && matches!(c.unit.as_str(), "item" | "pair" | "set" | "pack"))
}

#[derive(Debug, Serialize)]
pub struct Catalog {
    pub world_id: String,
    pub revision: i64,
    pub now_minute: i64,
    pub currency: String,
    pub offers: Vec<Offer>,
    pub products: Vec<Source>,
    pub more_products: bool,
}

#[derive(Debug, Serialize)]
pub struct Source {
    pub business_id: u32,
    pub business: String,
    pub product_id: u32,
    pub product: String,
    pub suggested_minor: i64,
    pub workshop: bool,
}

#[derive(Debug, Serialize)]
pub struct Offer {
    pub lot_id: i64,
    pub business_id: u32,
    pub business: String,
    pub city: String,
    pub product_id: u32,
    pub product: String,
    pub category: String,
    pub variant: String,
    pub price_minor: i64,
    pub remaining: u16,
    pub available: u16,
    pub channels: Vec<Channel>,
    pub auction: Option<Auction>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub controls: Option<Controls>,
}

#[derive(Debug, Serialize)]
pub struct Auction {
    pub end_minute: i64,
    pub claim_until: i64,
    pub state: &'static str,
    pub highest_minor: Option<i64>,
    pub min_bid_minor: Option<i64>,
}

#[derive(Debug, Serialize)]
pub struct Controls {
    pub owner: bool,
    pub pickup_local: bool,
    pub leading: bool,
    pub winner: bool,
}

pub(super) fn catalog(w: &World, pack: &Pack, world_id: &str, actor: Option<u32>) -> Catalog {
    let t = w.now.0;
    let mut offers = vec![];
    for (&lot_id, l) in &w.stores.lots {
        if l.withdrawn {
            continue;
        }
        let Some((b, p)) = l.edition.source(w, l.owner, w.now) else {
            continue;
        };
        let auction = l.edition.bid_end.map(|end| Auction {
            end_minute: end,
            claim_until: end + CLAIM_MINUTES,
            highest_minor: l.high.as_ref().map(|h| h.amount_minor),
            min_bid_minor: (l.open(t) && l.min_bid() <= MAX_PRICE).then(|| l.min_bid()),
            state: if l.claimed {
                "claimed"
            } else if l.open(t) {
                "open"
            } else if l.held(t) {
                "awarded"
            } else if l.high.is_some() {
                "expired"
            } else if l.remaining == 0 {
                "sold"
            } else {
                "closed"
            },
        });
        let controls = actor.map(|id| {
            let leading = l.high.as_ref().is_some_and(|h| h.actor == id);
            let buyer = &w.residents[&id];
            Controls {
                owner: id == l.owner,
                pickup_local: buyer.city == b.city
                    && buyer.away.as_ref().is_none_or(|(_, until)| *until <= w.now),
                leading: leading && l.open(t),
                winner: leading && l.held(t) && !l.open(t),
            }
        });
        let channels = [
            Channel::Workshop,
            Channel::Amazon,
            Channel::Etsy,
            Channel::Rozetka,
            Channel::Ebay,
        ]
        .into_iter()
        .filter(|&s| l.supports(s))
        .collect();
        offers.push(Offer {
            lot_id,
            business_id: b.id,
            business: b.name.clone(),
            city: b.city.clone(),
            product_id: p.id,
            product: p.name.clone(),
            category: p.category.clone(),
            variant: l.edition.variant.clone(),
            price_minor: l.edition.price_minor,
            remaining: l.remaining,
            available: l.free(t),
            channels,
            auction,
            controls,
        });
    }
    let mut products = vec![];
    let mut more_products = false;
    if let Some(who) = actor {
        'outer: for b in w
            .businesses
            .values()
            .filter(|b| b.open && b.owner == who && b.founded <= w.now)
        {
            for p in b
                .products
                .iter()
                .filter(|p| tangible(pack, p) && product(b, p.id).is_some())
            {
                if products.len() == 64 {
                    more_products = true;
                    break 'outer;
                }
                let amount = (p.price_minor as f64 * pack.inflation_at(w.now)).round() as i64;
                products.push(Source {
                    business_id: b.id,
                    business: b.name.clone(),
                    product_id: p.id,
                    product: p.name.clone(),
                    suggested_minor: amount.clamp(1, MAX_PRICE),
                    workshop: workshop(b),
                });
            }
        }
    }
    Catalog {
        world_id: world_id.into(),
        revision: w.journal_revision,
        now_minute: t,
        currency: pack.world.currency.clone(),
        offers,
        products,
        more_products,
    }
}
