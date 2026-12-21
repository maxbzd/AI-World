//! Local, deterministic policy for comparing *actual* web opens, not installs.
//! The engine adapter supplies public catalogue facts and only the actor's own history.
use std::collections::BTreeMap;

pub const DAY: i64 = 1440;
pub type Key = (u32, u32); // resident publisher, published work
/// One validated open. Journal order disambiguates any number of opens in one minute.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Opening {
    pub minute: i64,
    pub receipt_seq: i64,
    pub product: Key,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    Audience,
    Balanced,
}
#[derive(Clone, Debug)]
pub struct Offer {
    pub key: Key,
    pub audience: usize, // public aggregate, never a list
    pub colleague: bool, // currently share a real R6 employer with publisher
    pub quality: u8,     // published quality, not future revenue
    pub due: i64,        // actual licence outlay for this resident now
    pub local: bool,     // published in this resident's city
}
#[derive(Clone, Copy, Debug)]
pub struct Context {
    pub actor: u32,
    pub seed: u64,
    pub now: i64,
    pub cash: i64,
    pub cap: i64,
    pub local_interest: u8,
    pub openness: u8,
}
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Factors {
    pub value: i32,
    pub colleagues: i32,
    pub habit: i32,
    pub audience: i32,
    pub price: i32,
    pub switching: i32,
    pub occasion: i32,
}
impl Factors {
    pub fn total(&self) -> i32 {
        self.value + self.colleagues + self.habit + self.audience - self.price - self.switching
            + self.occasion
    }
}
fn draw(seed: u64, keys: &[u64]) -> u64 {
    keys.iter().fold(seed, |s, &k| crate::rng::mix(s, k))
}
// All quantities on the right are visible to the actor or their own actions.
// No private colleague usage, normalizing against competitors, or brand-name bonus.
pub fn factors(c: Context, o: &Offer, history: &[Opening], m: Mode) -> Factors {
    let day = c.now.div_euclid(DAY) as u64;
    let recent = |n| {
        history
            .iter()
            .filter(move |v| c.now.saturating_sub(n * DAY) < v.minute && v.minute <= c.now)
    };
    let habit = recent(14).filter(|v| v.product == o.key).count().min(3) as i32 * 4;
    let switch = recent(14)
        .max_by_key(|v| v.receipt_seq)
        .filter(|v| v.product != o.key)
        .map_or(0, |_| 3 + (100 - c.openness.min(100) as i32) / 15);
    let aud = (o.audience.min(255) + 1).ilog2() as i32;
    // Stable key per resident/day/product. Menu order does not change the draw.
    let occasion = (draw(
        c.seed,
        &[151, c.actor as u64, day, o.key.0 as u64, o.key.1 as u64],
    ) % 43) as i32
        - 21;
    if m == Mode::Audience {
        return Factors {
            value: 17,
            audience: aud * 8,
            occasion,
            ..Default::default()
        };
    }
    Factors {
        value: i32::from(o.quality.min(100)) / 3
            + if o.local {
                i32::from(c.local_interest.min(100)) / 12
            } else {
                0
            },
        colleagues: if o.colleague { 9 } else { 0 },
        habit,
        audience: aud * 3,
        price: if o.due > 0 {
            (1 + (o.due / 500).min(24)
                + o.due
                    .saturating_mul(32)
                    .checked_div(c.cash.max(1))
                    .unwrap_or(32)
                    .min(32)) as i32
        } else {
            0
        },
        switching: switch,
        occasion,
    }
}
pub fn choose(
    c: Context,
    offers: &[Offer],
    history: &[Opening],
    m: Mode,
) -> Option<(Key, Factors, i32)> {
    if c.now < 0
        || c.cap < 0
        || history
            .iter()
            .any(|v| v.minute <= c.now && v.minute.div_euclid(DAY) == c.now.div_euclid(DAY))
    {
        return None;
    }
    let outside = 10
        + (draw(
            c.seed,
            &[151_001, c.actor as u64, c.now.div_euclid(DAY) as u64],
        ) % 42) as i32;
    let mut ranking = BTreeMap::new();
    for o in offers {
        if o.key.0 == c.actor
            || o.due < 0
            || o.due > c.cap
            || o.due > c.cash.max(0)
            || o.quality > 100
        {
            continue;
        }
        let f = factors(c, o, history, m);
        if f.total() > outside {
            ranking.insert(
                (
                    f.total(),
                    draw(
                        c.seed,
                        &[151_002, c.actor as u64, o.key.0 as u64, o.key.1 as u64],
                    ),
                    o.key,
                ),
                (o.key, f, outside),
            );
        }
    }
    ranking.into_values().next_back()
}
#[cfg(test)]
mod tests {
    use super::*;
    fn c() -> Context {
        Context {
            actor: 4,
            seed: 151001,
            now: DAY * 31,
            cash: 10000,
            cap: 10000,
            local_interest: 75,
            openness: 50,
        }
    }
    fn offer(key: Key) -> Offer {
        Offer {
            key,
            audience: 0,
            colleague: false,
            quality: 68,
            due: 0,
            local: false,
        }
    }
    fn open(minute: i64, receipt_seq: i64, product: Key) -> Opening {
        Opening { minute, receipt_seq, product }
    }
    #[test]
    fn independent_terms() {
        let c = c();
        let base = offer((1, 1));
        let f = |o: &Offer, h: &[Opening]| factors(c, o, h, Mode::Balanced);
        let init = f(&base, &[]);
        let mut q = base.clone();
        q.quality = 80;
        assert!(f(&q, &[]).value > init.value);
        q = base.clone();
        q.colleague = true;
        assert_eq!(
            f(&q, &[]),
            Factors {
                colleagues: 9,
                ..init
            }
        );
        q = base.clone();
        q.due = 5000;
        assert!(f(&q, &[]).price > init.price);
        q = base.clone();
        q.audience = 15;
        assert_eq!(
            f(&q, &[]),
            Factors {
                audience: 12,
                ..init
            }
        );
        assert_eq!(
            f(&base, &[open(c.now - DAY, 21, base.key)]),
            Factors { habit: 4, ..init }
        );
        assert!(f(&base, &[open(c.now - DAY, 21, (3, 9))]).switching > 0);
        assert_eq!(
            f(&base, &[open(c.now - 14 * DAY, 20, (3, 9)), open(c.now + 1, 30, base.key)]),
            init
        );
    }
    #[test]
    fn no_future_or_double_open_and_no_own_purchase() {
        let c = c();
        let o = offer((1, 1));
        assert!(choose(c, &[o.clone()], &[open(c.now, 21, o.key)], Mode::Balanced).is_none());
        assert!(
            choose(
                c,
                &[Offer {
                    key: (4, 1),
                    ..o.clone()
                }],
                &[],
                Mode::Balanced
            )
            .is_none()
        );
        assert!(
            choose(
                c,
                &[Offer {
                    due: 10001,
                    ..o.clone()
                }],
                &[],
                Mode::Balanced
            )
            .is_none()
        );
        assert_eq!(
            choose(c, &[o.clone()], &[], Mode::Balanced),
            choose(c, &[o.clone()], &[open(c.now + 1, 21, o.key)], Mode::Balanced)
        );
    }
    #[test]
    fn latest_is_saved_receipt_even_when_minutes_match() {
        let c = c();
        let a = offer((1, 151));
        let b = offer((3, 151));
        let minute = c.now - DAY;
        for (first, last) in [(&a, &b), (&b, &a)] {
            let mut saved = [
                open(minute, 125, first.key),
                open(minute, 126, last.key),
                // Higher sequence alone does not turn a future or expired open into history.
                open(c.now + 1, 132, first.key),
                open(c.now - 14 * DAY, 133, first.key),
            ];
            for _ in 0..2 {
                let old = factors(c, first, &saved, Mode::Balanced);
                let current = factors(c, last, &saved, Mode::Balanced);
                assert_eq!((old.switching, current.switching), (6, 0));
                assert_eq!((old.habit, current.habit), (4, 4));
                assert!(choose(c, &[a.clone(), b.clone()], &[
                    open(c.now, 135, last.key),
                ], Mode::Balanced).is_none());
                saved.reverse();
            }
        }
    }
    #[test]
    fn order_independent_nonexclusive_and_outside() {
        let mut c = c();
        let a = offer((1, 7));
        let b = offer((2, 7));
        let mut h = vec![];
        let mut outside = 0;
        for _ in 0..120 {
            c.now += DAY;
            let p = choose(c, &[a.clone(), b.clone()], &h, Mode::Balanced);
            assert_eq!(p, choose(c, &[b.clone(), a.clone()], &h, Mode::Balanced));
            if let Some((k, ..)) = p {
                h.push(open(c.now, h.len() as i64 + 1, k))
            } else {
                outside += 1
            }
        }
        assert!(
            outside > 0 && h.iter().any(|v| v.product == a.key) && h.iter().any(|v| v.product == b.key)
        );
    }
}
