//! The social network, as arithmetic. A language model writes what a resident posts; reach, likes
//! and audience growth are computed here from skill, personality and the audience already won,
//! with a heavy-tailed luck factor (most posts vanish, a few spread). The audience counts people
//! outside the simulated sample too, so a creator can grow far beyond the number of residents.

pub mod reading;
pub mod identity;

use crate::pack::SocialCfg;
use crate::rng::Rng;
use crate::world::Resident;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Engagement {
    pub likes: u32,
    pub comments: u32,
    pub new_followers: u32,
}

/// How good a post is (0.05..1): craft and charm of its author, times a bit of luck.
pub fn post_quality(author: &Resident, rng: &mut Rng) -> f64 {
    quality_at(author, author.skill, rng)
}

fn quality_at(author: &Resident, craft: f32, rng: &mut Rng) -> f64 {
    let base = 0.25 + 0.35 * craft as f64 / 100.0 + 0.2 * author.traits.extraversion as f64 + 0.2 * author.traits.openness as f64;
    (base * rng.lognormal(1.0, 0.3)).clamp(0.05, 1.0)
}

pub fn post_engagement(cfg: &SocialCfg, author: &Resident, world_seed: u64, rng: &mut Rng) -> Engagement {
    engagement_at(cfg, author, author.skill, world_seed, rng)
}

pub(crate) fn engagement_at(cfg: &SocialCfg, author: &Resident, craft: f32, world_seed: u64, rng: &mut Rng) -> Engagement {
    let q = quality_at(author, craft, rng);
    // Each account has a lasting appeal (niche, voice, talent): most stay small, a few take off.
    let appeal = Rng::keyed(world_seed, &[0xA99EA1, author.id as u64]).lognormal(1.0, cfg.appeal_sigma);
    let mut luck = rng.lognormal(1.0, 1.0);
    if rng.chance(cfg.viral_chance) {
        luck *= cfg.viral_multiplier;
    }
    // People reached grow with the audience, with diminishing returns, and with a floor for discovery.
    let reach = libm::pow(author.followers as f64 + cfg.reach_floor, cfg.reach_exponent) * (0.04 + 0.3 * q) * appeal * luck;
    let saturation = (1.0 - author.followers as f64 / cfg.audience_cap).max(0.0);
    let likes = (reach * (0.1 + 0.25 * q)).round() as u32;
    let comments = (likes as f64 * (0.05 + 0.1 * q)).round() as u32;
    let new_followers = (reach * (0.02 + 0.06 * q) * saturation).round() as u32;
    Engagement { likes, comments, new_followers }
}

/// Monthly sponsorship income in kopiykas: an audience above the threshold that keeps posting.
pub fn creator_income_minor(cfg: &SocialCfg, followers: u32, posts_last_30_days: u32, inflation: f64) -> i64 {
    if followers < cfg.sponsorship_min_followers {
        return 0;
    }
    let activity = (posts_last_30_days as f64 / 8.0).min(1.0);
    (followers as f64 * cfg.sponsorship_uah_per_follower_month * activity * 100.0 * inflation).round() as i64
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::*;
    use crate::pack::Pack;
    use crate::time::SimTime;
    use crate::world::Resident;
    use std::collections::{BTreeMap, BTreeSet};
    use std::path::Path;

    pub(super) fn person(followers: u32, skill: f32) -> Resident {
        Resident {
            observed: None, attention: None, stipend: None,
            id: 1,
            name: "T".into(),
            sex: Sex::Female,
            born: SimTime(0),
            traits: Traits { openness: 0.6, conscientiousness: 0.5, extraversion: 0.6, agreeableness: 0.5, neuroticism: 0.5 },
            body: Body { health: 80.0, energy: 70.0, fitness: 50.0, appearance: 50.0, mood: 60.0 },
            skill,
            district: "podilskyi".into(),
            profession: None,
            occupation: None,
            wage_minor: 0,
            cash_minor: 0,
            owns_home: true,
            lifestyle: Tier::Standard,
            relations: BTreeMap::new(),
            items: vec![],
            diary: vec![],
            alive: true,
            died: None,
            last_distress: None,
            followers,
            following: BTreeSet::new(),
            inbox: vec![],
            last_read: SimTime(0),
            employer: None,
            day_counts: (0, 0, 0, 0),
            wake_at: None,
            city: "kyiv".into(),
            citizenship: "UA".into(),
            languages: BTreeMap::new(),
            permit: None,
            visas: vec![],
            cases: vec![],
            offer: None,
            away: None,
            visitor_until: None,
            knowledge: vec![],
            move_plan: None,
            home_city: "kyiv".into(),
            life: Default::default(),
            portrait: None,
            marital: Default::default(),
            partner: None,
            partner_since: None,
            loans: vec![],
            deposit_minor: 0,
            home_value_minor: 0,
            properties: vec![],
            vehicles: vec![],
            bankrupt_until: None,
            credit: 60.0,
            degree_level: 0,
            degree_program: String::new(),
            studying: None,
            job_since: None,
            last_raise: None,
            mother: None,
            father: None,
            children: vec![],
            pregnant: None,
            family_plan: Default::default(),
            conditions: vec![],
            record: vec![],
            jail_until: None,
            unsolved: vec![],
            works: vec![],
            deployed: false,
            real: false,
            threads: Default::default(),
        }
    }

    fn cfg() -> SocialCfg {
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap().social
    }

    #[test]
    fn engagement_is_deterministic() {
        let c = cfg();
        let p = person(100, 50.0);
        let a = post_engagement(&c, &p, 7, &mut Rng::keyed(1, &[1]));
        let b = post_engagement(&c, &p, 7, &mut Rng::keyed(1, &[1]));
        assert_eq!(a, b);
    }

    /// A year of daily posting from nothing, for many different accounts.
    fn year_of_posting(c: &SocialCfg, skill: f32, account: u32) -> u32 {
        let mut p = person(0, skill);
        p.id = account;
        for day in 0..365u64 {
            let e = post_engagement(c, &p, 1, &mut Rng::keyed(account as u64, &[day]));
            p.followers += e.new_followers;
        }
        p.followers
    }

    #[test]
    fn a_blogosphere_is_mostly_small_with_a_rare_giant() {
        let c = cfg();
        let mut f: Vec<u32> = (1..=200).map(|a| year_of_posting(&c, 50.0, a)).collect();
        f.sort();
        let median = f[100] as f64;
        let p90 = f[180] as f64;
        let top = f[199] as f64;
        assert!(median < 3000.0, "most daily bloggers stay small in a year: median {median}");
        assert!(p90 > 3.0 * median, "the successful ones pull far ahead: p90 {p90} vs median {median}");
        assert!(top > 20_000.0 && top < c.audience_cap, "a rare account becomes an influencer, within the market cap: {top}");
    }

    #[test]
    fn craft_helps() {
        let c = cfg();
        let avg = |skill: f32| -> f64 { (1..=150).map(|a| (year_of_posting(&c, skill, a) as f64).ln_1p()).sum::<f64>() / 150.0 };
        assert!(avg(90.0) > avg(10.0));
    }

    #[test]
    fn sponsorship_needs_audience_and_activity() {
        let c = cfg();
        assert_eq!(creator_income_minor(&c, 100, 20, 1.0), 0);
        let lazy = creator_income_minor(&c, 5000, 1, 1.0);
        let active = creator_income_minor(&c, 5000, 12, 1.0);
        assert!(active > 4 * lazy && lazy > 0);
    }
}
