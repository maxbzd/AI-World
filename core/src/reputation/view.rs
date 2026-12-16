use super::*;
use crate::{sim::Sim, time::MIN_PER_DAY};
use anyhow::{Result, ensure};

pub const WINDOW_DAYS: i64 = 90;

/// Distinct confirmed buyers, not a random sample of all customers. The
/// Wilson range describes sensitivity to small n, not a guarantee of quality.
#[derive(Debug, Serialize, PartialEq)]
pub struct Score {
    pub buyers: usize,
    pub positive: usize,
    pub positive_fraction: Option<f64>,
    pub wilson_95: Option<[f64; 2]>,
    pub mean_stars: Option<f64>,
    pub small_sample: bool,
}
impl Score {
    fn of(values: impl Iterator<Item = u8>) -> Self {
        let (mut n, mut p, mut stars) = (0usize, 0usize, 0u64);
        for v in values {
            n += 1;
            p += usize::from(v >= 4);
            stars += u64::from(v);
        }
        let fraction = (n > 0).then(|| p as f64 / n as f64);
        let range = fraction.map(|f| {
            let k = n as f64;
            let z = 1.959963984540054;
            let z2 = z * z;
            let center = (k * f + z2 / 2.) / (k + z2);
            let d = z * libm::sqrt(k * f * (1. - f) + z2 / 4.) / (k + z2);
            [
                if p == 0 { 0. } else { (center - d).max(0.) },
                if p == n { 1. } else { (center + d).min(1.) },
            ]
        });
        Self {
            buyers: n,
            positive: p,
            positive_fraction: fraction,
            wilson_95: range,
            mean_stars: (n > 0).then(|| stars as f64 / n as f64),
            small_sample: n < 5,
        }
    }
}

#[derive(Debug, Serialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Credit {
    NotTracked,
    None,
    Partial,
    Full,
}

/// No private IDs, address, payment details or uncontrolled text.
#[derive(Debug, Serialize, PartialEq)]
pub struct Card {
    pub review: i64,
    pub version: i64,
    pub product: u32,
    pub age_days: i64,
    pub feedback: Feedback,
    pub corrections: u32,
    pub answer: Option<Reply>,
    pub answered_earlier: bool,
    pub credit: Credit,
    pub counted: bool,
}
#[derive(Debug, Serialize, PartialEq)]
pub struct Summary {
    pub revision: i64,
    pub minute: i64,
    pub seller: BusinessId,
    pub product: Option<u32>,
    pub observations: usize,
    pub recent_observations: usize,
    pub score: Score,
    pub cards: Vec<Card>,
}

impl Sim {
    /// Pass None for product to get the seller score (not an average of
    /// product ratings). 20 newest visible experiences; aggregate over all.
    pub fn review_summary(
        &self,
        access: Access<'_>,
        orders: Option<&dyn Orders>,
        seller: BusinessId,
        product: Option<u32>,
    ) -> Result<Option<Summary>> {
        let w = &self.world;
        let Ok((world, _)) = access.session(w) else {
            return Ok(None);
        };
        let Some(b) = w.businesses.get(&seller) else {
            return Ok(None);
        };
        if !b.open || product.is_some_and(|id| !b.products.iter().any(|p| p.id == id)) {
            return Ok(None);
        }
        let tx = self.review_snapshot()?;
        let mut recent = 0;
        let mut latest = BTreeMap::new();
        let mut cards = Vec::new();
        let mut observations = 0;
        for (&id, e) in &w.reputation.entries {
            let p = e.proof;
            if e.withdrawn
                || p.seller != seller
                || product.is_some_and(|x| p.product != x)
                || p.buyer == b.owner
                || !actor(w, p.buyer, w.now)
                || !actor(w, b.owner, w.now)
            {
                continue;
            }
            let credit = match p.purchase {
                Purchase::Direct { .. } => {
                    ensure!(p.intact(&tx, world)?, "review source changed");
                    Credit::NotTracked
                }
                Purchase::Order { .. } => {
                    let Some((current, refund)) = self.proof_for(world, p.purchase, orders)? else {
                        continue;
                    };
                    ensure!(current == p, "inconsistent order source");
                    match refund {
                        None => Credit::None,
                        Some(f) if f.full => Credit::Full,
                        Some(_) => Credit::Partial,
                    }
                }
            };
            observations += 1;
            let minutes = w.now.0 - p.received_minute;
            ensure!(minutes >= 0, "review from the future");
            let ordinal = match p.purchase {
                Purchase::Direct { action, .. } => action,
                _ => 0,
            };
            let key = (p.received_minute, p.received_seq, ordinal);
            if minutes < WINDOW_DAYS * MIN_PER_DAY {
                recent += 1;
                // A correction, a new request key, or a response from the
                // seller cannot make an old purchase look more recent.
                let stars = if product.is_some() {
                    e.feedback.product_stars
                } else {
                    e.feedback.seller_stars
                };
                let v = latest.entry(p.buyer).or_insert((key, id, stars));
                if v.0 < key {
                    *v = (key, id, stars)
                }
            }
            let card = Card {
                review: id,
                version: e.version,
                product: p.product,
                age_days: minutes / MIN_PER_DAY,
                feedback: e.feedback,
                corrections: e.corrections,
                answer: e.answer,
                answered_earlier: e.answered_earlier,
                credit,
                counted: false,
            };
            let i = cards.partition_point(|(other, _, _)| *other > key);
            if i < 20 {
                cards.insert(i, (key, p.buyer, card));
                cards.truncate(20);
            }
        }
        let cards = cards
            .into_iter()
            .map(|(_, buyer, mut card)| {
                card.counted = latest.get(&buyer).is_some_and(|x| x.1 == card.review);
                card
            })
            .collect();
        Ok(Some(Summary {
            revision: w.journal_revision,
            minute: w.now.0,
            seller,
            product,
            observations,
            recent_observations: recent,
            score: Score::of(latest.values().map(|v| v.2)),
            cards,
        }))
    }
}
