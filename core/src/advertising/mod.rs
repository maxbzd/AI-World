//! Contextual placement in the AI World simulation. No external ad service.
//! Selection cannot inspect World, viewers, messages, follower lists or even
//! post bodies. The caller must issue a new public grant for each rendering.
//! The optional runtime/registration requires the exact #87 and #142 revisions
//! in lab/internet-2027/152-advertising; no stand-in wallet in a normal game.
use crate::time::SimTime;
use serde::{Deserialize, Serialize};
use std::cmp::Reverse;

pub const NOTICE: &str = "Реклама · вымышленный мир AI World";
const MAX: i64 = (1 << 53) - 1;
const MAX_SLOTS: i64 = 8;

/// Public inventory, including the author's price per *completed* read.
/// The creator and sponsor must each accept these terms. Stable IDs, not
/// names. The service company is the in-world settlement counterparty.
#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Offer {
    pub world_id: String,
    pub app_id: i64,
    pub account_id: i64,
    pub version: i64,
    pub service: u32,
    pub author: u32,
    pub post_id: u32,
    pub created: SimTime,
    pub expires: SimTime,
    pub topic: String,
    pub rate_minor: i64,
}

/// Trusted platform projection, not client input. Keep private material
/// out of this list entirely, even when the viewer is a group member.
pub struct Grant<'a> {
    pub offer: &'a Offer,
    pub public_likes: u32,
    pub public: bool,
    pub live: bool,
    pub creator_consents: bool,
    pub allowed: bool,
}

pub struct Brief<'a> {
    pub world_id: &'a str,
    pub topic: &'a str,
    pub app_id: Option<i64>,
    pub author: Option<u32>,
    pub budget_minor: i64,
}
#[derive(Debug, Clone, Copy)]
pub enum Rank {
    LowestPrice,
    PublicLikes,
}

impl Offer {
    fn valid(&self, world: &str, at: SimTime) -> bool {
        self.world_id == world
            && !world.is_empty()
            && world.len() <= 80
            && world
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"-_.".contains(&c))
            && !matches!(world, "." | "..")
            && self.service > 0
            && self.author > 0
            && self.post_id > 0
            && [self.app_id, self.account_id, self.version, self.rate_minor]
                .iter()
                .all(|x| (1..=MAX).contains(x))
            && self.created.0 >= 0
            && self.created <= at
            && self.expires.0 <= MAX
            && at < self.expires
            && at.0 - self.created.0 < crate::time::MIN_PER_WEEK
            && !self.topic.is_empty()
            && self.topic.trim() == self.topic
            && self.topic.chars().count() <= 40
            && !self.topic.chars().any(char::is_control)
    }
}

impl Grant<'_> {
    fn permits(&self, world: &str, at: SimTime) -> bool {
        self.live
            && self.public
            && self.allowed
            && self.creator_consents
            && self.offer.valid(world, at)
    }
}

pub fn choose<'a>(
    b: &Brief<'_>,
    now: SimTime,
    offers: &[Grant<'a>],
    rank: Rank,
) -> Option<&'a Offer> {
    if !(1..=MAX).contains(&b.budget_minor) {
        return None;
    }
    offers
        .iter()
        .filter(|g| {
            let o = g.offer;
            g.permits(b.world_id, now)
                && o.topic == b.topic
                && o.rate_minor <= b.budget_minor
                && b.app_id.is_none_or(|v| v == o.app_id)
                && b.author.is_none_or(|v| v == o.author)
        })
        .min_by_key(|g| {
            let o = g.offer;
            let likes = if matches!(rank, Rank::PublicLikes) {
                g.public_likes
            } else {
                0
            };
            (
                Reverse(likes),
                o.rate_minor,
                o.app_id,
                o.account_id,
                o.post_id,
                Reverse(o.version),
            )
        })
        .map(|g| g.offer)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Contract {
    pub company: u32,
    pub offer: Offer,
    pub budget_minor: i64,
    /// Price of a paid pass from the sponsoring company, distinct from
    /// the publisher's fee. A pass is not proof of a subsequent visit.
    pub pass_minor: i64,
}

#[derive(Debug, Clone, Copy, Eq, PartialEq, Serialize)]
pub struct Quote {
    pub slots: i64,
    pub hold_minor: i64,
    pub unreserved_minor: i64,
}

impl Contract {
    /// The remainder never leaves the till. Only unclaimed full holds
    /// can become cancellation credits.
    pub fn quote(&self, world: &str, at: SimTime) -> Option<Quote> {
        if !self.offer.valid(world, at)
            || self.company == 0
            || self.company == self.offer.service
            || !(1..=MAX).contains(&self.budget_minor)
            || !(1..=MAX / MAX_SLOTS).contains(&self.pass_minor)
        {
            return None;
        }
        let slots = (self.budget_minor / self.offer.rate_minor).min(MAX_SLOTS);
        let hold_minor = slots * self.offer.rate_minor;
        (slots > 0).then_some(Quote {
            slots,
            hold_minor,
            unreserved_minor: self.budget_minor - hold_minor,
        })
    }
}

/// Separate the historical synthetic estimate from booked sponsor money.
/// Offsets are confined to the next monthly settlement; no negative payout.
pub fn remaining_estimate(estimate_minor: i64, already_paid_minor: i64) -> i64 {
    estimate_minor
        .saturating_sub(already_paid_minor.max(0))
        .max(0)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn offer(post: u32, rate: i64) -> Offer {
        Offer {
            world_id: "w".into(),
            app_id: 1,
            account_id: 11,
            author: 1,
            post_id: post,
            service: 7,
            version: 1,
            created: SimTime(10),
            expires: SimTime(100),
            topic: "work".into(),
            rate_minor: rate,
        }
    }
    fn grant(o: &Offer, likes: u32) -> Grant<'_> {
        Grant {
            offer: o,
            public_likes: likes,
            live: true,
            allowed: true,
            creator_consents: true,
            public: true,
        }
    }
    fn brief() -> Brief<'static> {
        Brief {
            world_id: "w",
            topic: "work",
            app_id: None,
            author: None,
            budget_minor: 401,
        }
    }

    #[test]
    fn public_only_and_current_even_for_high_likes() {
        let a = offer(101, 100);
        let b = Offer {
            app_id: 2,
            account_id: 21,
            ..offer(102, 200)
        };
        let offers = [grant(&a, 2), grant(&b, 999)];
        assert_eq!(
            choose(&brief(), SimTime(10), &offers, Rank::LowestPrice),
            Some(&a)
        );
        assert_eq!(
            choose(&brief(), SimTime(10), &offers, Rank::PublicLikes),
            Some(&b)
        );
        for bad in [
            Grant {
                public: false,
                ..grant(&b, 999)
            },
            Grant {
                allowed: false,
                ..grant(&b, 999)
            },
            Grant {
                live: false,
                ..grant(&b, 999)
            },
            Grant {
                creator_consents: false,
                ..grant(&b, 999)
            },
        ] {
            assert_eq!(
                choose(
                    &brief(),
                    SimTime(10),
                    &[bad, grant(&a, 2)],
                    Rank::PublicLikes
                ),
                Some(&a)
            );
        }
        assert_eq!(
            choose(
                &Brief {
                    app_id: Some(1),
                    author: Some(1),
                    ..brief()
                },
                SimTime(20),
                &offers,
                Rank::PublicLikes
            ),
            Some(&a)
        );
        for t in [9, 100] {
            assert_eq!(
                choose(&brief(), SimTime(t), &offers, Rank::LowestPrice),
                None
            );
        }
        for b in [
            Brief {
                topic: "other",
                ..brief()
            },
            Brief {
                world_id: "w2",
                ..brief()
            },
            Brief {
                author: Some(2),
                ..brief()
            },
            Brief {
                budget_minor: 99,
                ..brief()
            },
        ] {
            assert_eq!(choose(&b, SimTime(10), &offers, Rank::LowestPrice), None);
        }
    }

    #[test]
    fn hold_is_bounded_and_integral() {
        let mut c = Contract {
            offer: offer(101, 100),
            company: 5,
            budget_minor: 401,
            pass_minor: 50,
        };
        let q = |x: &Contract| x.quote("w", SimTime(30));
        assert_eq!(
            q(&c),
            Some(Quote {
                slots: 4,
                hold_minor: 400,
                unreserved_minor: 1
            })
        );
        c.budget_minor = MAX;
        assert_eq!(q(&c).unwrap().slots, 8);
        c.budget_minor = MAX + 1;
        assert!(q(&c).is_none());
        c.budget_minor = 100;
        c.offer.rate_minor = 0;
        assert!(q(&c).is_none());
        c.offer.rate_minor = -1;
        assert!(q(&c).is_none());
        c.offer.rate_minor = 101;
        assert!(q(&c).is_none());
    }

    #[test]
    fn monthly_money_is_max_not_sum() {
        for a in [0, 1, 500, 12_345, i64::MAX] {
            for b in [0, 1, 500, 12_345, i64::MAX] {
                assert_eq!(b + remaining_estimate(a, b), a.max(b));
            }
        }
    }
}
