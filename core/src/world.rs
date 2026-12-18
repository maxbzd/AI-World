//! World state: a pure fold over the event log. No dice, no prices, no models in here.

use crate::events::Event;
use crate::mind::{BusinessView, FundingView, InboxView, NearbyView, OpeningView, PersonView, PostView, ProductView, ResidentView, ShopView, ThreadView};
use crate::model::*;
use crate::rng::{fnv1a, mix};
use crate::time::{MIN_PER_DAY, SimTime};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const DIARY_LEN: usize = 40;
const INBOX_LEN: usize = 20;
const POSTS_KEEP: usize = 400;
const MONTH_MIN: f64 = 30.44 * 1440.0;
/// A message can wake its recipient at most this many times a day; further ones wait for the weekly
/// reflection. Bounds the cost of conversations (each wake-up is a model call).
const MAX_MESSAGE_WAKES_PER_DAY: u32 = 3;

/// When a recipient is woken for a message that arrived at `at`: a few hours later, a fixed
/// function of the arrival time and the recipient.
pub fn message_wake_time(at: SimTime, to: ResidentId) -> SimTime {
    at.plus_minutes(30 + (mix(0x4D5347, mix(to as u64, at.0 as u64)) % 330) as i64)
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct OwnedItem {
    pub category: String,
    pub tier: Tier,
    pub bought_at: SimTime,
    pub valid_days: i64,
}

/// A private message waiting in an inbox.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Msg {
    pub from: ResidentId,
    pub text: String,
    pub at: SimTime,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Resident {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attention: Option<u8>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stipend: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub observed: Option<bool>,
    pub id: ResidentId,
    pub name: String,
    pub sex: Sex,
    pub born: SimTime,
    pub traits: Traits,
    pub body: Body,
    pub skill: f32,
    pub district: String,
    pub profession: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub occupation: Option<Occupation>,
    pub wage_minor: i64,
    pub cash_minor: i64,
    pub owns_home: bool,
    pub lifestyle: Tier,
    pub relations: BTreeMap<ResidentId, f32>,
    pub items: Vec<OwnedItem>,
    pub diary: Vec<String>,
    pub alive: bool,
    pub died: Option<SimTime>,
    pub last_distress: Option<SimTime>,
    /// Audience size: followers of any kind, including people outside the simulated sample.
    pub followers: u32,
    /// Residents this person follows; their posts appear in the feed.
    pub following: BTreeSet<ResidentId>,
    pub inbox: Vec<Msg>,
    /// Messages that arrived after this moment are unread.
    pub last_read: SimTime,
    /// The business that pays this resident's wage, if any.
    pub employer: Option<BusinessId>,
    /// (day index, messages sent, posts published, message wake-ups) for the daily limits.
    pub day_counts: (i64, u32, u32, u32),
    /// When this resident is next woken to answer a message. Part of the state, so a reopened
    /// world and a world that never stopped agree.
    pub wake_at: Option<SimTime>,
    /// The city this resident lives in.
    pub city: String,
    /// Country of citizenship (ISO alpha-2).
    pub citizenship: String,
    /// Skill in each language, 0..1.
    pub languages: BTreeMap<String, f32>,
    pub permit: Option<Permit>,
    pub visas: Vec<Visa>,
    pub cases: Vec<Case>,
    pub offer: Option<ForeignOffer>,
    /// A stay away from home: (city, until).
    pub away: Option<(String, SimTime)>,
    /// How long the resident may stay in the country they live in without a permit or citizenship.
    pub visitor_until: Option<SimTime>,
    /// What the resident has found out (research on moving abroad), newest last.
    pub knowledge: Vec<String>,
    /// The city (id) this resident has decided to move to, if any.
    #[serde(default)]
    pub move_plan: Option<String>,
    /// Where life began: the city to which a resident without the right to stay is sent back.
    pub home_city: String,
    /// Counters of the whole life, for rankings and the dossier.
    #[serde(default)]
    pub life: Lifetime,
    /// The full written character, once the person has been cast.
    #[serde(default)]
    pub portrait: Option<Portrait>,
    #[serde(default)]
    pub marital: Marital,
    #[serde(default)]
    pub partner: Option<ResidentId>,
    #[serde(default)]
    pub partner_since: Option<SimTime>,
    #[serde(default)]
    pub loans: Vec<Loan>,
    /// Money on the bank deposit.
    #[serde(default)]
    pub deposit_minor: i64,
    /// What the flat the person owns was worth when bought or last revalued (0 if none).
    #[serde(default)]
    pub home_value_minor: i64,
    /// Real estate other than the home the person lives in.
    #[serde(default)]
    pub properties: Vec<crate::assets::Property>,
    #[serde(default)]
    pub vehicles: Vec<crate::assets::Vehicle>,
    #[serde(default)]
    pub bankrupt_until: Option<SimTime>,
    /// Credit score 0..100.
    #[serde(default = "default_credit")]
    pub credit: f32,
    /// Highest education reached: 0 none, 1 college, 2 bachelor, 3 master, 4 doctorate.
    #[serde(default)]
    pub degree_level: u8,
    #[serde(default)]
    pub degree_program: String,
    #[serde(default)]
    pub studying: Option<Study>,
    #[serde(default)]
    pub job_since: Option<SimTime>,
    #[serde(default)]
    pub last_raise: Option<SimTime>,
    #[serde(default)]
    pub mother: Option<ResidentId>,
    #[serde(default)]
    pub father: Option<ResidentId>,
    #[serde(default)]
    pub children: Vec<ResidentId>,
    /// (due date, father) while expecting a child.
    #[serde(default)]
    pub pregnant: Option<(SimTime, ResidentId)>,
    #[serde(default)]
    pub family_plan: FamilyPlan,
    #[serde(default)]
    pub conditions: Vec<Condition>,
    #[serde(default)]
    pub record: Vec<Offence>,
    #[serde(default)]
    pub jail_until: Option<SimTime>,
    /// Crimes nobody has noticed yet, by kind.
    #[serde(default)]
    pub unsolved: Vec<String>,
    #[serde(default)]
    pub works: Vec<Work>,
    /// Serving in the army (called up): no civilian decisions, no job.
    #[serde(default)]
    pub deployed: bool,
    /// A real person added by the user: no romance counters, crime, serious illness, death or call-up.
    #[serde(default)]
    pub real: bool,
    /// The last few private messages with each person, both directions, oldest first.
    #[serde(default)]
    pub threads: BTreeMap<ResidentId, Vec<ThreadMsg>>,
}

/// One message of a conversation, as the resident remembers it.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ThreadMsg {
    /// True if this resident wrote it.
    pub out: bool,
    pub at: SimTime,
    pub text: String,
}

const THREAD_LEN: usize = 8;

impl Resident {
    pub fn remember_msg(&mut self, with: ResidentId, out: bool, at: SimTime, text: &str) {
        let th = self.threads.entry(with).or_default();
        th.push(ThreadMsg { out, at, text: text.to_string() });
        if th.len() > THREAD_LEN {
            th.remove(0);
        }
    }
}

fn default_credit() -> f32 {
    60.0
}

impl Resident {
    /// The next id for something the person buys that is tracked (property, vehicle): never reused.
    pub fn next_asset_id(&self) -> u32 {
        self.life.assets_bought + 1
    }

    /// The flat the person lives in (if they own it) becomes a property they own elsewhere in the world:
    /// it keeps its mortgage and can be let, sold or lived in again.
    pub fn home_to_property(&mut self, t: SimTime) {
        if !self.owns_home {
            return;
        }
        let id = self.next_asset_id();
        self.life.assets_bought += 1;
        let mut loan = None;
        for l in self.loans.iter_mut().filter(|l| l.kind == "mortgage") {
            l.kind = "mortgage_inv".into();
            loan.get_or_insert(l.id);
        }
        self.properties.push(crate::assets::Property {
            id,
            kind: "flat".into(),
            city: self.city.clone(),
            district: self.district.clone(),
            area_m2: 40.0,
            bought_at: t,
            paid_minor: self.home_value_minor,
            value_minor: self.home_value_minor,
            loan,
            rent_minor: 0,
            vacant_months: 0,
        });
        self.owns_home = false;
        self.home_value_minor = 0;
    }

    /// The person moves into one of their properties and lives there (no rent, no tenants).
    pub fn move_into_property(&mut self, pos: usize) {
        let p = self.properties.remove(pos);
        self.owns_home = true;
        self.home_value_minor = p.value_minor;
        self.district = p.district.clone();
        if let Some(lid) = p.loan {
            for l in self.loans.iter_mut().filter(|l| l.id == lid) {
                l.kind = "mortgage".into();
            }
        }
    }

    pub fn age(&self, now: SimTime) -> u32 {
        now.years_since(self.born).max(0.0) as u32
    }

    pub fn has_active(&self, category: &str, now: SimTime) -> bool {
        self.items.iter().any(|i| {
            i.category == category && (i.valid_days == 0 || i.bought_at.plus_days(i.valid_days) > now)
        })
    }

    pub fn can_talk_here(&self, other: &Resident, now: SimTime) -> bool {
        self.id != other.id
            && self.city == other.city
            && self.district == other.district
            && [self, other].iter().all(|r| {
                r.alive && !r.deployed && r.away_now(now).is_none() && !r.jail_until.is_some_and(|until| until > now)
            })
    }

    /// The city this resident is visiting right now, if on a trip.
    pub fn away_now(&self, now: SimTime) -> Option<&str> {
        self.away.as_ref().filter(|(_, until)| *until > now).map(|(c, _)| c.as_str())
    }

    pub fn msgs_today(&self, now: SimTime) -> u32 {
        if self.day_counts.0 == now.0.div_euclid(MIN_PER_DAY) { self.day_counts.1 } else { 0 }
    }

    pub fn posts_today(&self, now: SimTime) -> u32 {
        if self.day_counts.0 == now.0.div_euclid(MIN_PER_DAY) { self.day_counts.2 } else { 0 }
    }

    pub fn message_wakes_today(&self, now: SimTime) -> u32 {
        if self.day_counts.0 == now.0.div_euclid(MIN_PER_DAY) { self.day_counts.3 } else { 0 }
    }

    pub fn unread(&self) -> impl Iterator<Item = &Msg> {
        self.inbox.iter().filter(|m| m.at > self.last_read)
    }
}

/// One thing a business sells. The price is in base-year kopiykas for the business's district.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Product {
    pub id: u32,
    pub name: String,
    pub category: String,
    pub price_minor: i64,
    pub quality: f32,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Business {
    pub id: BusinessId,
    pub name: String,
    pub archetype: String,
    pub pitch: String,
    pub owner: ResidentId,
    pub city: String,
    pub district: String,
    pub founded: SimTime,
    pub cash_minor: i64,
    /// How well the idea suits the market (0..1), rated once at founding.
    pub fit: f32,
    pub target_staff: u32,
    /// Typical wage for a new hire, base-year kopiykas per month.
    pub wage_minor: i64,
    /// Employee -> agreed base-year monthly wage.
    pub employees: BTreeMap<ResidentId, i64>,
    /// Investor -> share of the company (a fraction). The owner holds the rest.
    pub stakes: BTreeMap<ResidentId, f32>,
    pub reputation: f32,
    pub marketing: f32,
    pub open: bool,
    pub closed: Option<SimTime>,
    pub revenue_last: i64,
    pub profit_last: i64,
    pub months_loss: u32,
    /// (amount still asked, equity offered for it) while the owner looks for investors.
    pub funding_ask: Option<(i64, f32)>,
    pub products: Vec<Product>,
    /// Cash already received this month from named customers; the monthly step accounts for it.
    pub sales_month: i64,
    /// The fraction of the company the public holds (shares nobody named owns).
    #[serde(default)]
    pub float_pct: f32,
}

impl Business {
    pub fn months_open(&self, now: SimTime) -> f64 {
        (now.0 - self.founded.0).max(0) as f64 / MONTH_MIN
    }

    pub fn owner_share(&self) -> f32 {
        (1.0 - self.stakes.values().sum::<f32>() - self.float_pct).max(0.0)
    }
}

/// A club or community.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Group {
    pub id: u32,
    pub name: String,
    pub topic: String,
    pub founder: ResidentId,
    pub members: BTreeSet<ResidentId>,
    pub founded: SimTime,
}

impl Group {
    pub fn chair(&self) -> Option<ResidentId> {
        if self.members.contains(&self.founder) { Some(self.founder) } else { self.members.first().copied() }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PostRec {
    pub id: PostId,
    pub author: ResidentId,
    pub text: String,
    pub topic: String,
    pub likes: u32,
    pub comments: u32,
    pub at: SimTime,
}

#[derive(Clone, Debug, Default)]
pub struct World {
    pub pilots: crate::business::pilot::Ledger,
    pub paths: BTreeMap<ResidentId, crate::life::Path>,
    pub society: crate::society::Society,
    pub initiatives: crate::initiatives::Registry,
    pub initiative_plans: BTreeMap<u32, crate::intent_planner::IntentPlan>,
    pub discovery: crate::discovery::Discovery,
    pub projects: crate::projects::Projects,
    pub agendas: BTreeMap<ResidentId, crate::agenda::Agenda>,
    pub now: SimTime,
    pub start: SimTime,
    pub seed: u64,
    pub residents: BTreeMap<ResidentId, Resident>,
    pub businesses: BTreeMap<BusinessId, Business>,
    pub posts: Vec<PostRec>,
    pub post_count: u32,
    pub groups: BTreeMap<u32, Group>,
    pub last_group: u32,
    /// Price level (inflation) shown in views; set by the scheduler, never part of the state.
    pub price_level: f64,
    /// The pack's home city, where the founding population starts.
    pub home_city_name: String,
}

impl World {
    fn leave_group(&mut self, group: u32, id: ResidentId) {
        if let Some(g) = self.groups.get_mut(&group) {
            g.members.remove(&id);
            self.society.leave(group, id, g.members.is_empty());
            if g.members.is_empty() {
                self.groups.remove(&group);
            }
        }
    }

    fn close_commitments(&mut self, id: ResidentId, t: SimTime) {
        self.initiatives.close_for(id, t);
        self.projects.close_for(id, t);
        self.society.close_for(id, t);
        let groups: Vec<_> = self.groups.values().filter(|g| g.members.contains(&id)).map(|g| g.id).collect();
        for group in groups {
            self.leave_group(group, id);
        }
        self.leave_employer(id);
    }

    fn push_diary(&mut self, id: ResidentId, line: String) {
        if let Some(r) = self.residents.get_mut(&id) {
            r.diary.push(line);
            if r.diary.len() > DIARY_LEN {
                r.diary.remove(0);
            }
        }
    }

    pub fn next_business_id(&self) -> BusinessId {
        self.businesses.keys().next_back().map(|k| k + 1).unwrap_or(1)
    }

    pub fn next_post_id(&self) -> PostId {
        self.post_count + 1
    }

    /// Time of the oldest unread message, which decides when a recipient is woken.
    pub fn first_unread_at(&self, id: ResidentId) -> Option<SimTime> {
        self.residents.get(&id).and_then(|r| r.unread().map(|m| m.at).min())
    }

    fn leave_employer(&mut self, rid: ResidentId) {
        let Some(biz) = self.residents.get(&rid).and_then(|r| r.employer) else { return };
        if let Some(b) = self.businesses.get_mut(&biz) {
            b.employees.remove(&rid);
        }
        if let Some(r) = self.residents.get_mut(&rid) {
            r.employer = None;
        }
    }

    /// Same succession rule for recording and replay: partner, then oldest living adult child.
    pub(crate) fn business_heir(&self, id: ResidentId, t: SimTime) -> Option<ResidentId> {
        self.residents.get(&id).and_then(|r| {
            r.partner.filter(|p| self.residents.get(p).is_some_and(|x| x.alive))
                .or_else(|| r.children.iter().copied().filter(|k| self.residents.get(k).is_some_and(|x| x.alive && x.age(t) >= 18)).min_by_key(|k| self.residents[k].born))
        })
    }

    /// A single death may liquidate several companies. Check the combined exposure before
    /// emitting the event, not just each individual credit against the same opening balance.
    pub(crate) fn death_liquidations_fit(&self, owner: ResidentId, t: SimTime) -> bool {
        if self.business_heir(owner, t).is_some() { return true; }
        let mut total: BTreeMap<ResidentId, i128> = BTreeMap::new();
        for b in self.businesses.values().filter(|b| b.open && b.owner == owner) {
            let Some(credits) = self.checked_liquidation(b) else { return false };
            for (id, value) in credits { *total.entry(id).or_default() += i128::from(value); }
        }
        total.into_iter().all(|(id, amount)| {
            let r = &self.residents[&id];
            i128::from(r.cash_minor) + amount <= i128::from(i64::MAX)
                && i128::from(r.life.earned_business_payout) + amount <= i128::from(i64::MAX)
        })
    }

    /// Check every named wallet and its lifetime counter before changing anything.
    pub(crate) fn checked_liquidation(&self, b: &Business) -> Option<Vec<(ResidentId, i64)>> {
        let credits = crate::business::ownership_payouts(b, b.cash_minor.max(0))?;
        for (id, amount) in &credits {
            let r = self.residents.get(id)?;
            r.cash_minor.checked_add(*amount)?;
            r.life.earned_business_payout.checked_add(*amount)?;
        }
        Some(credits)
    }

    /// Closes a business: positive cash is paid out by ownership share, staff lose their jobs.
    fn close_business(&mut self, id: BusinessId, t: SimTime, reason: &str, settlement: Settlement) {
        let Some(b) = self.businesses.get(&id) else { return };
        if !b.open {
            return;
        }
        let payouts = match settlement {
            Settlement::Legacy => {
                // Historical events did not carry payout amounts; preserve old saves verbatim.
                let cash = b.cash_minor.max(0);
                let mut payouts: Vec<_> = b.stakes.iter().map(|(r, s)| (*r, (cash as f64 * *s as f64).round() as i64)).collect();
                payouts.push((b.owner, (cash as f64 * b.owner_share() as f64).round() as i64));
                payouts
            }
            Settlement::LargestRemainderV1 => {
                let Some(credits) = self.checked_liquidation(b) else { return };
                credits
            }
        };
        let b = self.businesses.get_mut(&id).expect("checked above");
        b.open = false;
        b.closed = Some(t);
        b.funding_ask = None;
        b.cash_minor = 0;
        let staff: Vec<ResidentId> = b.employees.keys().copied().collect();
        b.employees.clear();
        let (owner, name) = (b.owner, b.name.clone());
        for (rid, amount) in payouts {
            if let Some(r) = self.residents.get_mut(&rid) {
                r.cash_minor += amount;
                r.life.earned_business_payout += amount;
            }
        }
        for e in staff {
            if let Some(r) = self.residents.get_mut(&e) {
                r.employer = None;
                // A man in the army keeps his post when the firm he left behind closes.
                if !r.deployed {
                    r.profession = None;
                    r.occupation = None;
                    r.wage_minor = 0;
                }
            }
            self.push_diary(e, format!("{}: {} closed and I lost my job.", t.date_string(), name));
        }
        self.push_diary(owner, format!("{}: {} was closed ({reason}).", t.date_string(), name));
    }

    fn apply_delta(&mut self, t: SimTime, rid: ResidentId, d: &Delta) {
        if let Delta::Pilot { business, record } = d {
            self.pilots.apply(t, rid, *business, record);
            return;
        }
        if let Delta::Discovery { event } = d {
            self.discovery.record((**event).clone()).expect("invalid discovery event in trusted log");
            return;
        }
        if let Delta::Initiative { record } = d {
            self.initiatives.apply(rid, t, record);
            return;
        }
        if let Delta::Life { record } = d {
            self.paths.entry(rid).or_default().apply(t, record);
            return;
        }
        // Changes that touch more than one entity are handled first.
        match d {
            Delta::Message { to, text } => {
                self.agendas.entry(*to).or_default().remember(
                    t,
                    format!("От #{} · {}", rid, text.chars().take(300).collect::<String>()),
                    Some(rid),
                    2,
                );
                let day = t.0.div_euclid(MIN_PER_DAY);
                if let Some(r) = self.residents.get_mut(&rid) {
                    if r.day_counts.0 != day {
                        r.day_counts = (day, 0, 0, 0);
                    }
                    r.day_counts.1 += 1;
                    r.life.messages_sent += 1;
                    r.remember_msg(*to, true, t, text);
                }
                if let Some(rcv) = self.residents.get_mut(to) {
                    rcv.remember_msg(rid, false, t, text);
                    rcv.life.messages_received += 1;
                    rcv.inbox.push(Msg { from: rid, text: text.clone(), at: t });
                    if rcv.inbox.len() > INBOX_LEN {
                        rcv.inbox.remove(0);
                    }
                    if rcv.wake_at.is_none() && rcv.message_wakes_today(t) < MAX_MESSAGE_WAKES_PER_DAY {
                        rcv.wake_at = Some(message_wake_time(t, *to));
                    }
                }
                return;
            }
            Delta::Post { id, text, topic, likes, comments, new_followers } => {
                let day = t.0.div_euclid(MIN_PER_DAY);
                if let Some(r) = self.residents.get_mut(&rid) {
                    if r.day_counts.0 != day {
                        r.day_counts = (day, 0, 0, 0);
                    }
                    r.day_counts.2 += 1;
                    r.followers += new_followers;
                    r.life.posts += 1;
                    r.life.likes_received += *likes as u64;
                    r.life.comments_received += *comments as u64;
                    r.life.peak_followers = r.life.peak_followers.max(r.followers);
                }
                self.post_count = self.post_count.max(*id);
                self.posts.push(PostRec { id: *id, author: rid, text: text.clone(), topic: topic.clone(), likes: *likes, comments: *comments, at: t });
                if self.posts.len() > POSTS_KEEP {
                    self.posts.remove(0);
                }
                return;
            }
            Delta::Parent { parent, mother } => {
                if let Some(child) = self.residents.get_mut(&rid) {
                    if *mother { child.mother = Some(*parent); } else { child.father = Some(*parent); }
                    child.relations.entry(*parent).or_insert(0.6);
                }
                if let Some(adult) = self.residents.get_mut(parent) {
                    if !adult.children.contains(&rid) { adult.children.push(rid); }
                    adult.relations.entry(rid).or_insert(0.6);
                }
                return;
            }
            Delta::Remember { text } => {
                self.push_diary(rid, format!("{}: {}", t.date_string(), text));
                return;
            }
            Delta::Follow { target } => {
                let ok = self.residents.get(target).is_some_and(|x| x.alive) && *target != rid;
                if ok {
                    if let Some(r) = self.residents.get_mut(&rid) {
                        r.following.insert(*target);
                    }
                    if let Some(x) = self.residents.get_mut(target) {
                        x.followers += 1;
                        x.life.peak_followers = x.life.peak_followers.max(x.followers);
                    }
                }
                return;
            }
            Delta::Couple { with, status } => {
                for (me, other) in [(rid, *with), (*with, rid)] {
                    if let Some(r) = self.residents.get_mut(&me) {
                        let new = r.partner != Some(other);
                        r.marital = *status;
                        r.partner = Some(other);
                        if new {
                            r.partner_since = Some(t);
                            r.life.partners_total += 1;
                        }
                        if *status == Marital::Married {
                            r.life.marriages += 1;
                        }
                        r.body.mood = clamp100(r.body.mood + 6.0);
                    }
                }
                let (a, b) = (self.residents.get(&rid).map(|r| r.name.clone()), self.residents.get(with).map(|r| r.name.clone()));
                if let (Some(a), Some(b)) = (a, b) {
                    let what = if *status == Marital::Married { "we got married" } else { "we became a couple" };
                    self.push_diary(rid, format!("{}: with {b}, {what}.", t.date_string()));
                    self.push_diary(*with, format!("{}: with {a}, {what}.", t.date_string()));
                }
                return;
            }
            Delta::Uncouple { with } => {
                for (me, other) in [(rid, *with), (*with, rid)] {
                    if let Some(r) = self.residents.get_mut(&me) {
                        if r.partner == Some(other) {
                            r.marital = if r.marital == Marital::Married { Marital::Divorced } else { Marital::Single };
                            r.partner = None;
                            r.partner_since = None;
                            r.life.breakups += 1;
                            r.body.mood = clamp100(r.body.mood - 8.0);
                        }
                        let e = r.relations.entry(other).or_insert(0.0);
                        *e = (*e - 0.3).clamp(-1.0, 1.0);
                    }
                }
                let (a, b) = (self.residents.get(&rid).map(|r| r.name.clone()), self.residents.get(with).map(|r| r.name.clone()));
                if let (Some(a), Some(b)) = (a, b) {
                    self.push_diary(rid, format!("{}: we parted with {b}.", t.date_string()));
                    self.push_diary(*with, format!("{}: we parted with {a}.", t.date_string()));
                }
                return;
            }
            Delta::FoundBusiness { id, name, archetype, pitch, fit, capital_minor, city, district, target_staff, wage_minor } => {
                self.businesses.insert(
                    *id,
                    Business {
                        id: *id,
                        name: name.clone(),
                        archetype: archetype.clone(),
                        pitch: pitch.clone(),
                        owner: rid,
                        city: city.clone(),
                        district: district.clone(),
                        founded: t,
                        cash_minor: *capital_minor,
                        fit: *fit,
                        target_staff: *target_staff,
                        wage_minor: *wage_minor,
                        employees: BTreeMap::new(),
                        stakes: BTreeMap::new(),
                        reputation: 50.0,
                        marketing: 0.0,
                        open: true,
                        closed: None,
                        revenue_last: 0,
                        profit_last: 0,
                        months_loss: 0,
                        funding_ask: None,
                        products: vec![],
                        sales_month: 0,
                        float_pct: 0.0,
                    },
                );
                if let Some(r) = self.residents.get_mut(&rid) {
                    r.life.businesses_founded += 1;
                }
                self.push_diary(rid, format!("{}: I founded {} ({}).", t.date_string(), name, archetype));
                return;
            }
            Delta::BusinessCash { id, amount } => {
                if let Some(b) = self.businesses.get_mut(id) {
                    b.cash_minor += amount;
                }
                return;
            }
            Delta::BusinessMarketing { id, boost } => {
                if let Some(b) = self.businesses.get_mut(id) {
                    b.marketing = (b.marketing + boost).min(2.0);
                }
                return;
            }
            Delta::FundingAsk { id, amount_minor, equity_pct } => {
                if let Some(b) = self.businesses.get_mut(id) {
                    b.funding_ask = if *amount_minor > 0 { Some((*amount_minor, *equity_pct)) } else { None };
                }
                return;
            }
            Delta::GroupCreate { id, name, topic } => {
                self.last_group = self.last_group.max(*id);
                self.groups.insert(*id, Group { id: *id, name: name.clone(), topic: topic.clone(), founder: rid, members: [rid].into_iter().collect(), founded: t });
                if let Some(r) = self.residents.get_mut(&rid) {
                    r.body.mood = clamp100(r.body.mood + 3.0);
                }
                self.push_diary(rid, format!("{}: I founded the group \"{}\".", t.date_string(), name));
                return;
            }
            Delta::GroupJoin { id } => {
                let name = self.groups.get_mut(id).map(|g| {
                    g.members.insert(rid);
                    g.name.clone()
                });
                if let (Some(n), Some(r)) = (name, self.residents.get_mut(&rid)) {
                    r.body.mood = clamp100(r.body.mood + 2.0);
                    self.push_diary(rid, format!("{}: I joined \"{n}\".", t.date_string()));
                }
                return;
            }
            Delta::GroupLeave { id } => {
                self.leave_group(*id, rid);
                return;
            }
            Delta::Stake { business, pct } => {
                if let Some(b) = self.businesses.get_mut(business) {
                    let e = b.stakes.entry(rid).or_insert(0.0);
                    *e += pct;
                    if *e <= 1e-6 {
                        b.stakes.remove(&rid);
                    }
                }
                return;
            }
            Delta::Float { business, d_pct } => {
                if let Some(b) = self.businesses.get_mut(business) {
                    b.float_pct = (b.float_pct + d_pct).clamp(0.0, 1.0);
                }
                return;
            }
            Delta::Employ { business, wage_minor } => {
                self.leave_employer(rid);
                let name = self.businesses.get(business).map(|b| b.name.clone());
                if let Some(b) = self.businesses.get_mut(business) {
                    b.employees.insert(rid, *wage_minor);
                }
                if let Some(r) = self.residents.get_mut(&rid) {
                    r.employer = Some(*business);
                    r.profession = Some("employee".to_string());
                    r.occupation = None;
                    r.wage_minor = *wage_minor;
                    r.job_since = Some(t);
                }
                if let Some(n) = name {
                    self.push_diary(rid, format!("{}: I started working at {}.", t.date_string(), n));
                }
                return;
            }
            Delta::AddProduct { business, id, name, category, price_minor, quality } => {
                if let Some(b) = self.businesses.get_mut(business) {
                    b.products.push(Product { id: *id, name: name.clone(), category: category.clone(), price_minor: *price_minor, quality: *quality });
                }
                return;
            }
            Delta::SetPrice { business, product, price_minor } => {
                if let Some(p) = self.businesses.get_mut(business).and_then(|b| b.products.iter_mut().find(|p| p.id == *product)) {
                    p.price_minor = *price_minor;
                }
                return;
            }
            Delta::Sale { business, amount_minor } => {
                if let Some(b) = self.businesses.get_mut(business) {
                    b.cash_minor += amount_minor;
                    b.sales_month += amount_minor;
                }
                return;
            }
            Delta::CloseBiz { id, settlement } => {
                self.close_business(*id, t, "closed by the owner", *settlement);
                return;
            }
            Delta::MoveCity { .. } => self.leave_employer(rid),
            Delta::SetJob { .. } => self.leave_employer(rid),
            Delta::Quit => self.leave_employer(rid),
            Delta::Mobilize => self.leave_employer(rid),
            Delta::Convict { prison_months, .. } if *prison_months > 0 => self.leave_employer(rid),
            Delta::Raise { wage_minor } => {
                let biz = self.residents.get(&rid).and_then(|r| r.employer);
                if let Some(b) = biz.and_then(|b| self.businesses.get_mut(&b)) {
                    b.employees.insert(rid, *wage_minor);
                }
            }
            _ => {}
        }

        let Some(r) = self.residents.get_mut(&rid) else { return };
        match d {
            Delta::Cash { amount } => r.cash_minor += amount,
            Delta::Stat { stat, d } => match stat {
                Stat::Health => r.body.health = clamp100(r.body.health + d),
                Stat::Energy => r.body.energy = clamp100(r.body.energy + d),
                Stat::Fitness => r.body.fitness = clamp100(r.body.fitness + d),
                Stat::Appearance => r.body.appearance = clamp100(r.body.appearance + d),
                Stat::Mood => r.body.mood = clamp100(r.body.mood + d),
                Stat::Skill => r.skill = clamp100(r.skill + d),
            },
            Delta::Relation { with, d } => {
                let e = r.relations.entry(*with).or_insert(0.0);
                *e = (*e + d).clamp(-1.0, 1.0);
            }
            Delta::MoveTo { district } => r.district = district.clone(),
            Delta::MovePlan { city } => r.move_plan = city.clone(),
            Delta::MoveCity { city, district } => {
                if r.move_plan.as_deref() == Some(city.as_str()) {
                    r.move_plan = None;
                }
                // The flat they own stays behind as property; they may rent it out or sell it later.
                if *city != r.city {
                    r.home_to_property(t);
                }
                r.city = city.clone();
                r.district = district.clone();
                r.away = None;
                r.profession = None;
                r.occupation = None;
                r.wage_minor = 0;
                // Coming back to a flat they own: they move in.
                if let Some(pos) = r.properties.iter().position(|p| p.city == *city && matches!(p.kind.as_str(), "flat" | "flat2" | "house")) {
                    r.move_into_property(pos);
                }
                r.body.mood = clamp100(r.body.mood - 4.0);
                r.life.moves += 1;
            }
            Delta::TakeLoan { loan } => {
                r.loans.push(loan.clone());
                r.life.loans_taken += 1;
            }
            Delta::RepayLoan { id, amount_minor } => {
                let mut left = *amount_minor;
                if let Some(l) = r.loans.iter_mut().find(|l| l.id == *id) {
                    let paid = left.min(l.principal_minor);
                    l.principal_minor -= paid;
                    left -= paid;
                    if l.principal_minor > 0 {
                        l.payment_minor = crate::bank::annuity(l.principal_minor, l.apr, l.months_left);
                    }
                }
                let _ = left;
                r.loans.retain(|l| l.principal_minor > 0);
                r.credit = (r.credit + 1.0).min(100.0);
            }
            Delta::DepositMove { amount_minor } => {
                r.cash_minor -= amount_minor;
                r.deposit_minor = (r.deposit_minor + amount_minor).max(0);
            }
            Delta::Home { owns, value_minor, district } => {
                r.owns_home = *owns;
                r.home_value_minor = if *owns { *value_minor } else { 0 };
                if *owns {
                    r.district = district.clone();
                }
            }
            Delta::PropertyAdd { prop } => {
                r.life.assets_bought += 1;
                r.properties.push(prop.clone());
            }
            Delta::PropertyDrop { id } => {
                r.life.assets_sold += 1;
                r.properties.retain(|p| p.id != *id);
            }
            Delta::PropertyRent { id, rent_minor, vacant_months } => {
                if let Some(p) = r.properties.iter_mut().find(|p| p.id == *id) {
                    p.rent_minor = *rent_minor;
                    p.vacant_months = *vacant_months;
                }
            }
            Delta::PropertyValue { id, value_minor } => {
                if let Some(p) = r.properties.iter_mut().find(|p| p.id == *id) {
                    p.value_minor = *value_minor;
                }
            }
            Delta::MoveIntoProperty { id } => {
                if let Some(pos) = r.properties.iter().position(|p| p.id == *id) {
                    r.home_to_property(t);
                    if let Some(pos2) = r.properties.iter().position(|p| p.id == *id) {
                        r.move_into_property(pos2);
                    }
                    let _ = pos;
                }
            }
            Delta::VehicleAdd { v } => {
                r.life.assets_bought += 1;
                r.vehicles.push(v.clone());
            }
            Delta::VehicleDrop { id } => {
                r.life.assets_sold += 1;
                r.vehicles.retain(|v| v.id != *id);
            }
            Delta::VehicleUpdate { id, value_minor, km, condition, insured } => {
                if let Some(v) = r.vehicles.iter_mut().find(|v| v.id == *id) {
                    v.value_minor = *value_minor;
                    v.km = *km;
                    v.condition = *condition;
                    v.insured = *insured;
                }
            }
            Delta::StartWork { work } => r.works.push(work.clone()),
            Delta::Mobilize => {
                r.deployed = true;
                r.profession = Some("military".to_string());
                r.occupation = None;
                r.wage_minor = 2_000_000;
                r.job_since = Some(t);
                r.away = None;
                r.body.mood = clamp100(r.body.mood - 10.0);
            }
            Delta::Unsolved { kind } => {
                r.unsolved.push(kind.clone());
                r.life.crimes += 1;
            }
            Delta::Convict { kind, fine_minor, prison_months, from_unsolved } => {
                if *from_unsolved {
                    if let Some(i) = r.unsolved.iter().position(|k| k == kind) {
                        r.unsolved.remove(i);
                    }
                } else {
                    r.life.crimes += 1;
                }
                r.cash_minor -= fine_minor;
                r.record.push(Offence { kind: kind.clone(), at: t, fine_minor: *fine_minor, prison_months: *prison_months });
                r.body.mood = clamp100(r.body.mood - 10.0);
                if *prison_months > 0 {
                    r.jail_until = Some(t.plus_days(*prison_months as i64 * 30));
                    r.life.jail_days += *prison_months * 30;
                    r.profession = None;
                    r.occupation = None;
                    r.wage_minor = 0;
                    r.job_since = None;
                    r.away = None;
                }
            }
            Delta::Release => {
                r.jail_until = None;
                r.body.mood = clamp100(r.body.mood + 8.0);
            }
            Delta::Treated { kinds, until } => {
                for c in r.conditions.iter_mut().filter(|c| kinds.contains(&c.kind)) {
                    c.treated_until = Some(*until);
                }
            }
            Delta::Pregnant { due, father } => {
                r.pregnant = Some((*due, *father));
                r.body.energy = clamp100(r.body.energy - 5.0);
                r.body.mood = clamp100(r.body.mood + 4.0);
            }
            Delta::FamilyPlan { plan } => r.family_plan = *plan,
            Delta::Raise { wage_minor } => {
                r.wage_minor = *wage_minor;
                r.last_raise = Some(t);
                r.body.mood = clamp100(r.body.mood + 5.0);
            }
            Delta::Quit => {
                r.profession = None;
                r.occupation = None;
                r.wage_minor = 0;
                r.job_since = None;
                r.body.mood = clamp100(r.body.mood + 2.0);
            }
            Delta::Enroll { study } => r.studying = Some(study.clone()),
            Delta::DropOut => {
                r.studying = None;
                r.body.mood = clamp100(r.body.mood - 6.0);
            }
            Delta::Trip { city, until } => {
                r.away = Some((city.clone(), *until));
                r.life.trips += 1;
            }
            Delta::FileCase { case } => r.cases.push(case.clone()),
            Delta::Learned { note } => {
                r.knowledge.push(note.clone());
                if r.knowledge.len() > 6 {
                    r.knowledge.remove(0);
                }
            }
            Delta::Language { lang, d } => {
                let e = r.languages.entry(lang.clone()).or_insert(0.0);
                *e = (*e + d).clamp(0.0, 1.0);
            }
            Delta::GrantOffer { country, until, wage_factor } => r.offer = Some(ForeignOffer { country: country.clone(), until: *until, wage_factor: *wage_factor }),
            Delta::VisitorUntil { until } => r.visitor_until = *until,
            Delta::GainItem { category, tier, valid_days } => {
                r.items.retain(|i| i.valid_days == 0 || i.bought_at.plus_days(i.valid_days) > t);
                r.items.push(OwnedItem { category: category.clone(), tier: *tier, bought_at: t, valid_days: *valid_days });
            }
            Delta::SetJob { profession, wage_minor } => {
                r.profession = profession.clone();
                r.occupation = None;
                r.wage_minor = *wage_minor;
                r.job_since = profession.as_ref().map(|_| t);
            }
            _ => {}
        }
    }

    pub fn apply(&mut self, t: SimTime, ev: &Event) {
        match ev {
            Event::WorldCreated { seed, start, home_city, .. } => {
                self.home_city_name = home_city.clone();
                self.seed = *seed;
                self.start = *start;
                self.now = *start;
            }
            Event::Born { id, name, sex, born, traits, body, skill, district, profession, occupation, wage_minor, cash_minor, owns_home, lifestyle, citizenship, languages, mother, father, real, city } => {
                let start_city = city.clone().unwrap_or_else(|| self.home_city_name.clone());
                self.residents.insert(
                    *id,
                    Resident {
                        id: *id,
                        name: name.clone(),
                        sex: *sex,
                        born: *born,
                        traits: *traits,
                        body: *body,
                        skill: *skill,
                        district: district.clone(),
                        profession: profession.clone(),
                        occupation: occupation.clone(),
                        wage_minor: *wage_minor,
                        cash_minor: *cash_minor,
                        owns_home: *owns_home,
                        lifestyle: *lifestyle,
                        attention: None,
                        stipend: None,
                        observed: None,
                        relations: BTreeMap::new(),
                        items: vec![],
                        diary: vec![],
                        alive: true,
                        died: None,
                        last_distress: None,
                        followers: 0,
                        following: BTreeSet::new(),
                        inbox: vec![],
                        last_read: t.plus_minutes(-1),
                        employer: None,
                        day_counts: (i64::MIN, 0, 0, 0),
                        wake_at: None,
                        city: start_city.clone(),
                        citizenship: citizenship.clone(),
                        languages: languages.clone(),
                        permit: None,
                        visas: vec![],
                        cases: vec![],
                        offer: None,
                        away: None,
                        visitor_until: None,
                        knowledge: vec![],
                        move_plan: None,
                        home_city: start_city.clone(),
                        life: Lifetime::default(),
                        portrait: None,
                        marital: Marital::Single,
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
                        real: *real,
                        threads: BTreeMap::new(),
                        mother: *mother,
                        father: *father,
                        children: vec![],
                        pregnant: None,
                        family_plan: FamilyPlan::Neutral,
                        conditions: vec![],
                        record: vec![],
                        jail_until: None,
                        unsolved: vec![],
                        works: vec![],
                        deployed: false,
                    },
                );
                // A child of the world: link the family, and the parents rejoice.
                for (parent, other) in [(*mother, *father), (*father, *mother)] {
                    if let Some(pid) = parent {
                        if let Some(p) = self.residents.get_mut(&pid) {
                            p.children.push(*id);
                            if p.pregnant.is_some() {
                                p.pregnant = None;
                            }
                            p.body.mood = clamp100(p.body.mood + 10.0);
                            p.relations.insert(*id, 0.9);
                        }
                        if let Some(c) = self.residents.get_mut(id) {
                            c.relations.insert(pid, 0.9);
                        }
                        let _ = other;
                    }
                }
                if mother.is_some() || father.is_some() {
                    let by = mother.or(*father).unwrap_or(0);
                    let cname = self.residents.get(id).map(|r| r.name.clone()).unwrap_or_default();
                    for p in [*mother, *father].into_iter().flatten() {
                        self.push_diary(p, format!("{}: {cname} was born.", t.date_string()));
                    }
                    let _ = by;
                }
            }
            Event::Reflected { id, reason, thought, .. } => {
                if let Some(r) = self.residents.get_mut(id) {
                    if *reason == WakeReason::Message {
                        let day = t.0.div_euclid(MIN_PER_DAY);
                        if r.day_counts.0 != day {
                            r.day_counts = (day, 0, 0, 0);
                        }
                        r.day_counts.3 += 1;
                    }
                    r.last_read = t;
                    r.life.reflections += 1;
                    // Messages stamped later than now (the sender's clock ran ahead) stay unread and
                    // keep or get a wake-up; with none left, there is nothing to wake for.
                    let first_future = r.inbox.iter().filter(|m| m.at > t).map(|m| m.at).min();
                    r.wake_at = first_future.map(|f| r.wake_at.filter(|w| *w > t).unwrap_or_else(|| message_wake_time(f, *id)));
                }
                self.push_diary(*id, format!("{}: I thought: {}", t.date_string(), thought));
            }
            Event::ActionResolved { id, intent, actions } => {
                // Raw projections can be built without SavedReplay. A repeated or
                // mismatched sourced Follow must not credit another subscriber.
                if crate::social::reading::check(self, *id, t, actions).is_err() { return; }
                for a in actions {
                    if matches!(a.primitive, Primitive::Initiative { .. }) {
                        crate::intent_planner::IntentPlan::record(&mut self.initiative_plans, *id, a);
                    }
                    self.society.record(&self.residents, &self.groups, *id, t, a);
                }
                for a in actions {
                    if let Some(project) = self.projects.record(*id, t, a) {
                        if let Primitive::Contribute { entry, .. } = &a.primitive {
                            let peer = project.team[1 - project.side(*id).unwrap()];
                            let update = format!("«{}» · {} · {}", project.title, a.note, entry);
                            self.agendas.entry(peer).or_default().remember(t, update, Some(*id), 4);
                        }
                    }
                    self.agendas.entry(*id).or_default().record(t, intent, a);
                    if a.ok && matches!(a.primitive, Primitive::Plan { .. } | Primitive::Review { .. }) {
                        for (_, delta) in &a.effects {
                            if let Delta::Message { to, .. } = delta {
                                let waiting = self.agendas[id].active.iter().any(|p| p.to == Some(*to));
                                let contacts = &mut self.agendas.entry(*to).or_default().waiting;
                                if waiting {
                                    contacts.insert(*id);
                                } else {
                                    contacts.remove(id);
                                }
                            }
                        }
                    }
                    for (rid, d) in &a.effects {
                        self.apply_delta(t, *rid, d);
                    }
                }
                let summary: Vec<String> = actions
                    .iter()
                    .map(|a| {
                        if !a.note.is_empty() {
                            a.note.clone()
                        } else if a.ok {
                            "done".to_string()
                        } else {
                            "nothing happened".to_string()
                        }
                    })
                    .collect();
                self.push_diary(*id, format!("{}: I wanted to '{}' -> {}", t.date_string(), intent, summary.join("; ")));
            }
            Event::Payday { id, amount_minor } => {
                self.apply_delta(t, *id, &Delta::Cash { amount: *amount_minor });
                if let Some(r) = self.residents.get_mut(id) {
                    r.life.earned_wages += amount_minor;
                }
            }
            Event::LivingCosts { id, amount_minor, .. } => {
                self.apply_delta(t, *id, &Delta::Cash { amount: -*amount_minor });
                if let Some(r) = self.residents.get_mut(id) {
                    r.life.spent_living += amount_minor;
                }
            }
            Event::Effects { effects, .. } => {
                for (rid, d) in effects {
                    self.apply_delta(t, *rid, d);
                }
            }
            Event::Distress { id } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.last_distress = Some(t);
                }
                self.push_diary(*id, format!("{}: I am in financial trouble.", t.date_string()));
            }
            Event::BusinessMonthly { id, revenue_minor, profit_minor, wages, dividends, reputation_d, .. } => {
                let paid_out: i64 = dividends.iter().map(|(_, a)| *a).sum();
                if let Some(b) = self.businesses.get_mut(id) {
                    // Sales to named customers were credited when they happened.
                    b.cash_minor += profit_minor - paid_out - b.sales_month;
                    b.sales_month = 0;
                    b.revenue_last = *revenue_minor;
                    b.profit_last = *profit_minor;
                    b.reputation = (b.reputation + reputation_d).clamp(0.0, 100.0);
                    b.marketing *= 0.5;
                    b.months_loss = if b.cash_minor < 0 { b.months_loss + 1 } else { 0 };
                }
                for (rid, amount) in wages {
                    if let Some(r) = self.residents.get_mut(rid) {
                        r.cash_minor += amount;
                        r.life.earned_wages += amount;
                    }
                }
                for (rid, amount) in dividends {
                    if let Some(r) = self.residents.get_mut(rid) {
                        r.cash_minor += amount;
                        r.life.earned_dividends += amount;
                    }
                }
            }
            Event::Consumption { id, purchases, outside_minor } => {
                let total: i64 = purchases.iter().map(|(_, a)| *a).sum::<i64>() + outside_minor;
                if let Some(r) = self.residents.get_mut(id) {
                    r.cash_minor -= total;
                    r.life.spent_consumption += total;
                }
                for (b, amount) in purchases {
                    self.apply_delta(t, *id, &Delta::Sale { business: *b, amount_minor: *amount });
                }
            }
            Event::CaseDecided { id, case, approved, note, permit, visa, citizenship } => {
                if let Some(r) = self.residents.get_mut(id) {
                    if let Some(c) = r.cases.iter_mut().find(|c| c.id == *case) {
                        c.open = false;
                    }
                    if *approved {
                        r.life.cases_approved += 1;
                        if let Some(p) = permit {
                            r.permit = Some(p.clone());
                        }
                        if let Some(v) = visa {
                            r.visas.push(v.clone());
                        }
                        if let Some(c) = citizenship {
                            r.citizenship = c.clone();
                            r.permit = None;
                            r.visitor_until = None;
                        }
                    } else {
                        r.life.cases_refused += 1;
                        r.body.mood = clamp100(r.body.mood - 8.0);
                    }
                }
                self.push_diary(*id, format!("{}: application {}: {note}", t.date_string(), if *approved { "approved" } else { "rejected" }));
            }
            Event::StatusLost { id, reason, city, district } => {
                self.leave_employer(*id);
                if let Some(r) = self.residents.get_mut(id) {
                    r.city = city.clone();
                    r.district = district.clone();
                    r.permit = None;
                    r.visitor_until = None;
                    r.away = None;
                    r.profession = None;
                    r.occupation = None;
                    r.wage_minor = 0;
                    r.life.deportations += 1;
                    r.body.mood = clamp100(r.body.mood - 10.0);
                }
                self.push_diary(*id, format!("{}: had to leave: {reason}", t.date_string()));
            }
            Event::BusinessClosed { id, reason, settlement } => self.close_business(*id, t, reason, *settlement),
            Event::CreatorIncome { id, amount_minor, followers } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.cash_minor += amount_minor;
                    r.life.earned_creator += amount_minor;
                }
                self.push_diary(*id, format!("{}: sponsors paid me {:.0} UAH ({} followers).", t.date_string(), *amount_minor as f64 / 100.0, followers));
            }
            Event::Died { id, cause, settlement } => {
                self.close_commitments(*id, t);
                let heir = self.business_heir(*id, t);
                let owned: Vec<BusinessId> = self.businesses.values().filter(|b| b.open && b.owner == *id).map(|b| b.id).collect();
                for bid in owned {
                    match heir {
                        Some(h) => {
                            if let Some(b) = self.businesses.get_mut(&bid) {
                                b.owner = h;
                            }
                        }
                        None => self.close_business(bid, t, "the owner died", *settlement),
                    }
                }
                let partner = self.residents.get(id).and_then(|r| r.partner);
                if let Some(r) = self.residents.get_mut(id) {
                    r.alive = false;
                    r.died = Some(t);
                }
                if let Some(p) = partner.and_then(|p| self.residents.get_mut(&p)) {
                    p.marital = Marital::Widowed;
                    p.partner = None;
                    p.partner_since = None;
                    p.body.mood = clamp100(p.body.mood - 20.0);
                }
                self.push_diary(*id, format!("{}: died ({cause})", t.date_string()));
            }
            Event::Reseeded { seed } => self.seed = *seed,
            Event::Quotes { .. } => {}
            Event::GroupMonthly { group, pairs } => {
                let members: Vec<ResidentId> = self.groups.get(group).map(|g| g.members.iter().copied().collect()).unwrap_or_default();
                for m in members {
                    if let Some(r) = self.residents.get_mut(&m) {
                        r.body.mood = clamp100(r.body.mood + 1.5);
                    }
                }
                for (a, b) in pairs {
                    for (x, y) in [(*a, *b), (*b, *a)] {
                        if let Some(r) = self.residents.get_mut(&x) {
                            let e = r.relations.entry(y).or_insert(0.0);
                            *e = (*e + 0.03).clamp(-1.0, 1.0);
                        }
                    }
                }
            }
            Event::WorkMonthly { id, work, income_minor, finished_quality } => {
                let mut done: Option<String> = None;
                if let Some(r) = self.residents.get_mut(id) {
                    r.cash_minor += income_minor;
                    let mut bonus = 0.0f32;
                    if let Some(w) = r.works.iter_mut().find(|w| w.id == *work) {
                        w.income_minor += income_minor;
                        if w.published.is_none() {
                            w.months_left = w.months_left.saturating_sub(1);
                            r.body.energy = clamp100(r.body.energy - 3.0);
                            if let (Some(q), true) = (finished_quality, w.months_left == 0) {
                                w.quality = *q;
                                w.published = Some(t);
                                done = Some(w.title.clone());
                                bonus = 1.5;
                            }
                        }
                    }
                    if bonus > 0.0 {
                        r.skill = clamp100(r.skill + bonus);
                        r.body.mood = clamp100(r.body.mood + 8.0);
                    }
                }
                if let Some(title) = done {
                    self.push_diary(*id, format!("{}: I finished and published \"{title}\".", t.date_string()));
                }
            }
            Event::HealthMonthly { id, new, ended, worsened, health_d, mood_d, energy_d } => {
                let mut notes: Vec<String> = vec![];
                if let Some(r) = self.residents.get_mut(id) {
                    r.conditions.retain(|c| !ended.contains(&c.kind));
                    for c in r.conditions.iter_mut().filter(|c| worsened.contains(&c.kind)) {
                        c.severity = (c.severity + 1).min(3);
                    }
                    for c in new {
                        notes.push(format!("{}: I fell ill ({}).", t.date_string(), c.kind));
                        r.conditions.push(c.clone());
                    }
                    for k in ended {
                        notes.push(format!("{}: I recovered ({k}).", t.date_string()));
                    }
                    r.body.health = clamp100(r.body.health + health_d);
                    r.body.mood = clamp100(r.body.mood + mood_d);
                    r.body.energy = clamp100(r.body.energy + energy_d);
                }
                for n in notes {
                    self.push_diary(*id, n);
                }
            }
            Event::ChildCosts { id, amount_minor } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.cash_minor -= amount_minor;
                    r.life.spent_living += amount_minor;
                }
            }
            Event::Estate { from, transfers } => {
                if let Some(r) = self.residents.get_mut(from) {
                    r.cash_minor = 0;
                    r.deposit_minor = 0;
                    r.loans.clear();
                }
                let from_name = self.residents.get(from).map(|r| r.name.clone()).unwrap_or_default();
                for (heir, amount) in transfers {
                    if let Some(r) = self.residents.get_mut(heir) {
                        r.cash_minor += amount;
                        r.body.mood = clamp100(r.body.mood - 6.0);
                    }
                    self.push_diary(*heir, format!("{}: I inherited {:.0} UAH from {from_name}.", t.date_string(), *amount as f64 / 100.0));
                }
            }
            Event::Bequest { from, to, properties, vehicles, home } => {
                let (props, cars) = match self.residents.get_mut(from) {
                    Some(r) => {
                        let mut properties = properties.clone();
                        if *home {
                            r.home_to_property(t);
                            if let Some(p) = r.properties.last() {
                                properties.push(p.id);
                            }
                        }
                        let ps: Vec<_> = r.properties.iter().filter(|p| properties.contains(&p.id)).cloned().collect();
                        let cs: Vec<_> = r.vehicles.iter().filter(|v| vehicles.contains(&v.id)).cloned().collect();
                        r.properties.retain(|p| !properties.contains(&p.id));
                        r.vehicles.retain(|v| !vehicles.contains(&v.id));
                        (ps, cs)
                    }
                    None => (vec![], vec![]),
                };
                let from_name = self.residents.get(from).map(|r| r.name.clone()).unwrap_or_default();
                if let Some(h) = self.residents.get_mut(to) {
                    let (np, nc) = (props.len(), cars.len());
                    for mut p in props {
                        p.id = h.next_asset_id();
                        h.life.assets_bought += 1;
                        p.loan = None;
                        h.properties.push(p);
                    }
                    for mut v in cars {
                        v.id = h.next_asset_id();
                        h.life.assets_bought += 1;
                        v.loan = None;
                        h.vehicles.push(v);
                    }
                    if np + nc > 0 {
                        self.push_diary(*to, format!("{}: I inherited {np} property and {nc} vehicle(s) from {from_name}.", t.date_string()));
                    }
                }
            }
            Event::StudyMonthly { id, tuition_minor } => {
                let mut diploma = None;
                if let Some(r) = self.residents.get_mut(id) {
                    r.cash_minor -= tuition_minor;
                    if let Some(s) = r.studying.as_mut() {
                        s.months_left = s.months_left.saturating_sub(1);
                        if s.months_left == 0 {
                            diploma = Some((s.program.clone(), s.level, s.skill_bonus));
                        }
                    }
                    if let Some((program, level, bonus)) = &diploma {
                        r.studying = None;
                        r.degree_level = r.degree_level.max(*level);
                        if *level >= r.degree_level {
                            r.degree_program = program.clone();
                        }
                        r.skill = clamp100(r.skill + bonus);
                        r.body.mood = clamp100(r.body.mood + 10.0);
                    }
                }
                if let Some((program, _, _)) = diploma {
                    self.push_diary(*id, format!("{}: I graduated ({program}).", t.date_string()));
                }
            }
            Event::BankMonthly { id, deposit_interest_minor, payments, missed } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.deposit_minor += deposit_interest_minor;
                    r.life.interest_earned += deposit_interest_minor;
                    for (lid, interest, principal) in payments {
                        r.cash_minor -= interest + principal;
                        r.life.interest_paid += interest;
                        if let Some(l) = r.loans.iter_mut().find(|l| l.id == *lid) {
                            l.principal_minor -= principal;
                            l.months_left = l.months_left.saturating_sub(1);
                        }
                    }
                    r.loans.retain(|l| l.principal_minor > 0 && l.months_left > 0);
                    for lid in missed {
                        if let Some(l) = r.loans.iter_mut().find(|l| l.id == *lid) {
                            l.missed += 1;
                            // A late fee joins the debt.
                            l.principal_minor += l.payment_minor / 50;
                        }
                    }
                    if !payments.is_empty() && missed.is_empty() {
                        r.credit = (r.credit + 0.5).min(100.0);
                    }
                    if !missed.is_empty() {
                        r.credit = (r.credit - 8.0 * missed.len() as f32).max(0.0);
                    }
                }
                if !missed.is_empty() {
                    self.push_diary(*id, format!("{}: I could not make a loan payment.", t.date_string()));
                }
            }
            Event::Defaulted { id } => {
                if let Some(r) = self.residents.get_mut(id) {
                    let had_mortgage = r.loans.iter().any(|l| l.kind == "mortgage");
                    // The bank takes what the loans were secured on.
                    let lost: Vec<u32> = r.loans.iter().map(|l| l.id).collect();
                    r.properties.retain(|p| !p.loan.is_some_and(|l| lost.contains(&l)));
                    r.vehicles.retain(|v| !v.loan.is_some_and(|l| lost.contains(&l)));
                    r.loans.clear();
                    r.credit = 10.0;
                    r.life.defaults += 1;
                    r.bankrupt_until = Some(t.plus_days(5 * 365));
                    r.body.mood = clamp100(r.body.mood - 15.0);
                    if had_mortgage {
                        r.owns_home = false;
                        r.home_value_minor = 0;
                    }
                }
                self.push_diary(*id, format!("{}: I defaulted on my loans; the bank wrote them off.", t.date_string()));
            }
            Event::CoupleMonth { a, b, times } => {
                for (me, other) in [(*a, *b), (*b, *a)] {
                    if let Some(r) = self.residents.get_mut(&me) {
                        if *times > 0 {
                            r.life.intimate_times += times;
                            r.life.last_intimacy = Some(t);
                        }
                        let e = r.relations.entry(other).or_insert(0.0);
                        *e = (*e + if *times >= 3 { 0.03 } else if *times == 0 { -0.03 } else { 0.0 }).clamp(-1.0, 1.0);
                        r.body.mood = clamp100(r.body.mood + (*times as f32 - 2.0).clamp(-2.0, 3.0));
                    }
                }
            }
            Event::Portrait { id, portrait, initial_skill } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.body.appearance = clamp100(portrait.appearance.attractiveness);
                    r.skill = initial_skill.unwrap_or_else(|| r.skill.max(clamp100(portrait.mind.intelligence * 0.6)));
                    r.portrait = Some(portrait.clone());
                }
            }
            Event::God { targets, ops, note } => {
                for id in targets {
                    for op in ops {
                        if let GodOp::Meeting { text } = op {
                            let others:Vec<_>=targets.iter().filter(|who|*who!=id).filter_map(|who|self.residents.get(who).map(|r|(*who,r.name.clone()))).collect();
                            let names=others.iter().map(|(_,name)|name.as_str()).collect::<Vec<_>>().join(", ");
                            if let Some(r)=self.residents.get_mut(id) {
                                for (who,_) in others {
                                    let value=r.relations.entry(who).or_default();
                                    *value=(*value+0.1).min(1.);
                                }
                                r.portrait.get_or_insert_with(Portrait::default).memories.insert(0,format!("{} · Встреча с {names}. {text}",t.date_string()));
                            }
                        } else {
                            self.apply_god(t, *id, op);
                        }
                    }
                    if ops.iter().all(|op|matches!(op,GodOp::Observe{..}|GodOp::Attention{..})){continue;}
                    if let Some(r) = self.residents.get_mut(id) {
                        r.life.god_touches += 1;
                    }
                    let what: Vec<String> = ops.iter().map(|o| o.describe()).collect();
                    let note = if note.is_empty() { String::new() } else { format!(" ({note})") };
                    self.push_diary(*id, format!("{}: something outside my control happened: {}{note}.", t.date_string(), what.join(", ")));
                }
            }
        }
        // Peaks of wealth and audience, noted wherever money or followers may just have changed.
        let touched: Vec<ResidentId> = match ev {
            Event::BusinessMonthly { wages, dividends, .. } => wages.iter().chain(dividends.iter()).map(|(r, _)| *r).collect(),
            Event::ActionResolved { actions, .. } => actions.iter().flat_map(|a| a.effects.iter().map(|(r, _)| *r)).collect(),
            Event::God { targets, .. } => targets.clone(),
            Event::BusinessClosed { .. } => self.residents.keys().copied().collect(),
            e => e.subject().into_iter().collect(),
        };
        for id in touched {
            if let Some(r) = self.residents.get_mut(&id) {
                r.life.peak_cash = r.life.peak_cash.max(r.cash_minor);
                r.life.peak_followers = r.life.peak_followers.max(r.followers);
            }
        }
    }

    /// One of the player's operations on one person.
    fn apply_god(&mut self, t: SimTime, id: ResidentId, op: &GodOp) {
        match op {
            GodOp::MoveCity { city, district } => {
                self.leave_employer(id);
                self.apply_delta(t, id, &Delta::MoveCity { city: city.clone(), district: district.clone() });
                return;
            }
            GodOp::SetJob { .. } => self.leave_employer(id),
            GodOp::Kill => self.close_commitments(id, t),
            _ => {}
        }
        let Some(r) = self.residents.get_mut(&id) else { return };
        let minor = |uah: f64| (uah * 100.0).round() as i64;
        match op {
            GodOp::SetCash { uah } => r.cash_minor = minor(*uah),
            GodOp::AddCash { uah } => r.cash_minor += minor(*uah),
            GodOp::SetStat { stat, value } => match Stat::parse(stat) {
                Some(Stat::Health) => r.body.health = clamp100(*value),
                Some(Stat::Energy) => r.body.energy = clamp100(*value),
                Some(Stat::Fitness) => r.body.fitness = clamp100(*value),
                Some(Stat::Appearance) => r.body.appearance = clamp100(*value),
                Some(Stat::Mood) => r.body.mood = clamp100(*value),
                Some(Stat::Skill) => r.skill = clamp100(*value),
                None => {}
            },
            GodOp::SetTrait { name, value } => {
                let v = value.clamp(0.0, 1.0);
                match name.as_str() {
                    "openness" => r.traits.openness = v,
                    "conscientiousness" => r.traits.conscientiousness = v,
                    "extraversion" => r.traits.extraversion = v,
                    "agreeableness" => r.traits.agreeableness = v,
                    "neuroticism" => r.traits.neuroticism = v,
                    _ => {}
                }
            }
            GodOp::SetJob { profession, wage_uah } => {
                r.profession = profession.clone();
                r.occupation = None;
                r.wage_minor = minor(*wage_uah);
            }
            GodOp::SetCitizenship { country } => {
                r.citizenship = country.clone();
                r.permit = None;
                r.visitor_until = None;
            }
            GodOp::GrantPermit { country, years, allows_work } => {
                r.permit = Some(Permit {
                    country: country.clone(),
                    path: "god".into(),
                    kind: "granted".into(),
                    since: t,
                    until: t.plus_days((*years * 365.25).round() as i64),
                    allows_work: *allows_work,
                    years_to_citizenship: 0.0,
                });
                r.visitor_until = None;
            }
            GodOp::ClearPermit => r.permit = None,
            GodOp::SetRelation { with, value } => {
                r.relations.insert(*with, value.clamp(-1.0, 1.0));
            }
            GodOp::GiveItem { category, tier } => r.items.push(OwnedItem { category: category.clone(), tier: *tier, bought_at: t, valid_days: 0 }),
            GodOp::SetFollowers { n } => {
                r.followers = *n;
                r.life.peak_followers = r.life.peak_followers.max(*n);
            }
            GodOp::SetLanguage { lang, value } => {
                r.languages.insert(lang.clone(), value.clamp(0.0, 1.0));
            }
            GodOp::SetAge { years } => r.born = t.plus_days(-(*years as i64) * 365 - 180),
            GodOp::SetOwnsHome { value } => r.owns_home = *value,
            GodOp::Rename { name } => {
                if !name.trim().is_empty() {
                    r.name = name.trim().to_string();
                }
            }
            GodOp::Kill => {
                r.alive = false;
                r.died = Some(t);
            }
            GodOp::Revive => {
                r.alive = true;
                r.died = None;
                r.body.health = r.body.health.max(40.0);
            }
            GodOp::Attention { weeks } => r.attention = Some(*weeks),
            GodOp::Observe { enabled } => r.observed = Some(*enabled),
            GodOp::Meeting { .. } => {}
            GodOp::Stipend { uah } => r.stipend = (*uah>0).then_some(*uah),
            GodOp::Shock { percent } => r.cash_minor -= (r.cash_minor.max(0) as i128 * i128::from(*percent)/100) as i64,
            GodOp::Memory { text, replace } => {
                let memories = &mut r.portrait.get_or_insert_with(Portrait::default).memories;
                if let Some(i)=*replace {
                    if let Some(old)=memories.get_mut(i){*old=text.clone();}
                } else { memories.insert(0, text.clone()); }
            }
            GodOp::Whisper { text } => {
                r.inbox.push(Msg { from: 0, text: text.clone(), at: t });
                if r.inbox.len() > INBOX_LEN {
                    r.inbox.remove(0);
                }
                if r.wake_at.is_none() {
                    r.wake_at = Some(t.plus_minutes(5));
                }
            }
            GodOp::MoveCity { .. } => {}
        }
    }

    /// What a resident (and, later, the model that plays them) is allowed to see.
    pub fn expected_reports(&self, id: ResidentId) -> Vec<String> {
        let mut reports = Vec::new();
        if let Some(agenda) = self.agendas.get(&id) {
            for sender in &agenda.waiting {
                let Some(person) = self.residents.get(sender).filter(|r| r.alive) else {
                    continue;
                };
                for plan in self.agendas[sender].active.iter().filter(|p| p.to == Some(id)) {
                    reports.push((
                        plan.due,
                        format!("{} · {} (#{}): {}", plan.date, person.name, sender, plan.goal),
                    ));
                }
            }
        }
        reports.sort();
        reports.into_iter().map(|(_, s)| s).collect()
    }

    pub fn view(&self, id: ResidentId, now: SimTime) -> ResidentView {
        self.view_at(id, now, false)
    }

    // A previously resolved plan can have a later timestamp than the
    // current reflection. Preserve legacy request bytes when disabled.
    pub(crate) fn view_at(&self, id: ResidentId, now: SimTime, posts_as_of: bool) -> ResidentView {
        let r = &self.residents[&id];
        let name_of = |rid: ResidentId| if rid == 0 { "an inner voice".to_string() } else { self.residents.get(&rid).map(|x| x.name.clone()).unwrap_or_else(|| format!("#{rid}")) };
        let mut nearby: Vec<NearbyView> = self
            .residents
            .values()
            .filter(|o| r.can_talk_here(o, now))
            .map(|o| NearbyView { id: o.id, name: o.name.clone(), closeness: r.relations.get(&o.id).copied().unwrap_or(0.0) })
            .collect();
        nearby.sort_by(|a, b| b.closeness.partial_cmp(&a.closeness).unwrap().then(a.id.cmp(&b.id)));
        nearby.truncate(8);
        let mut owns: Vec<String> = r.items.iter().filter(|i| r.has_active(&i.category, now)).map(|i| i.category.clone()).collect();
        owns.sort();
        owns.dedup();
        let skip = r.diary.len().saturating_sub(8);

        let mut unread: Vec<&Msg> = r.unread().filter(|m| m.at <= now).collect();
        let skip_msgs = unread.len().saturating_sub(5);
        let inbox: Vec<InboxView> = unread
            .drain(skip_msgs..)
            .map(|m| InboxView { from_id: m.from, from: name_of(m.from), text: m.text.clone(), date: m.at.date_string() })
            .collect();

        let society = self.society.view(self, id, now, false);
        // People worth knowing about: friends, recent contacts and the nearest neighbours.
        let recent = now.plus_days(-21);
        let mut people: Vec<PersonView> = Vec::new();
        {
            let mut ids: Vec<ResidentId> = Vec::new();
            for (k, th) in &r.threads {
                if th.last().is_some_and(|m| m.at >= recent) {
                    ids.push(*k);
                }
            }
            for (k, c) in &r.relations {
                if *c >= 0.1 && !ids.contains(k) {
                    ids.push(*k);
                }
            }
            for n in nearby.iter().take(4) {
                if !ids.contains(&n.id) {
                    ids.push(n.id);
                }
            }
            for k in ids.into_iter().take(10) {
                let Some(o) = self.residents.get(&k).filter(|o| o.alive && o.id != id) else { continue };
                let c = r.relations.get(&k).copied().unwrap_or(0.0);
                let bond = if c < 0.05 { "barely know each other" } else if c < 0.2 { "acquaintances" } else if c < 0.5 { "friendly" } else { "close" };
                let last = r.threads.get(&k).and_then(|th| th.last()).map(|m| {
                    let days = ((now.0 - m.at.0) / MIN_PER_DAY).max(0);
                    let when = if days == 0 { "today".to_string() } else if days == 1 { "yesterday".to_string() } else { format!("{days} days ago") };
                    format!("; last message {when}, written by {}", if m.out { "you" } else { "them" })
                });
                let report = society.reports.iter().find(|r| r.person == k && r.confidence > 0);
                let place = if r.can_talk_here(o, now) {
                    "nearby".to_owned()
                } else if let Some(obs) = report {
                    format!("last known in {} / {} ({}% confidence)", obs.city, obs.district, obs.confidence)
                } else {
                    "whereabouts unknown".to_owned()
                };
                people.push(PersonView {
                    id: o.id,
                    name: o.name.clone(),
                    age: o.age(now),
                    job: report.and_then(|r| r.job.clone()),
                    district: report.map(|r| r.district.clone()).unwrap_or_default(),
                    closeness: c,
                    note: format!("{bond}; {place}{}", last.unwrap_or_default()),
                });
            }
        }
        // The conversations that matter now: people who wrote and wait for an answer, then the latest chats.
        let mut thread_views: Vec<ThreadView> = Vec::new();
        {
            let mut keys: Vec<(bool, SimTime, ResidentId)> = r
                .threads
                .iter()
                .filter_map(|(k, th)| {
                    let last = th.last()?;
                    let waiting = th.iter().any(|m| !m.out && m.at > r.last_read && m.at <= now);
                    (waiting || last.at >= now.plus_days(-5)).then_some((waiting, last.at, *k))
                })
                .collect();
            keys.sort_by(|a, b| b.cmp(a));
            for (_, _, k) in keys.into_iter().take(3) {
                let th = &r.threads[&k];
                let who = name_of(k);
                let lines = th
                    .iter()
                    .filter(|m| m.at <= now)
                    .rev()
                    .take(6)
                    .collect::<Vec<_>>()
                    .into_iter()
                    .rev()
                    .map(|m| format!("{} {}: {}", m.at.date_string(), if m.out { "you".to_string() } else { who.clone() }, m.text.chars().take(160).collect::<String>()))
                    .collect();
                thread_views.push(ThreadView { with_id: k, with: who, lines });
            }
        }

        // Feed: the latest post of each followed account (21 days), plus the week's top post overall.
        let cutoff = now.plus_days(-21);
        let mut feed: Vec<PostView> = Vec::new();
        let mut seen: BTreeSet<ResidentId> = BTreeSet::new();
        for p in self.posts.iter().rev() {
            if posts_as_of && (p.at > now || p.at < cutoff) {
                continue;
            }
            if p.at < cutoff {
                break;
            }
            if r.following.contains(&p.author) && seen.insert(p.author) && feed.len() < 4 {
                feed.push(PostView { author_id: p.author, author: name_of(p.author), text: p.text.clone(), likes: p.likes, date: p.at.date_string(), trending: false });
            }
        }
        let week = now.plus_days(-7);
        if let Some(p) = self.posts.iter().filter(|p| p.at >= week && (!posts_as_of || p.at <= now) && p.author != id && !seen.contains(&p.author)).max_by_key(|p| (p.likes, p.id)) {
            feed.push(PostView { author_id: p.author, author: name_of(p.author), text: p.text.clone(), likes: p.likes, date: p.at.date_string(), trending: true });
        }

        let level = if self.price_level > 0.0 { self.price_level } else { 1.0 };
        let product_view = |p: &Product| ProductView { id: p.id, name: p.name.clone(), price_uah: p.price_minor as f64 * level / 100.0, quality: p.quality };
        let my_business = self.businesses.values().find(|b| b.open && b.owner == id).map(|b| BusinessView {
            id: b.id,
            name: b.name.clone(),
            archetype: b.archetype.clone(),
            cash_uah: b.cash_minor as f64 / 100.0,
            employees: b.employees.len(),
            target_staff: b.target_staff,
            revenue_last_uah: b.revenue_last as f64 / 100.0,
            profit_last_uah: b.profit_last as f64 / 100.0,
            reputation: b.reputation,
            months_open: b.months_open(now) as u32,
            seeking_funding: b.funding_ask.is_some(),
            typical_wage_uah: b.wage_minor as f64 / 100.0,
            products: b.products.iter().map(&product_view).collect(),
        });
        let employer = r.employer.and_then(|b| self.businesses.get(&b)).map(|b| b.name.clone());

        let mut openings: Vec<&Business> = self
            .businesses
            .values()
            .filter(|b| b.open && b.owner != id && Some(b.id) != r.employer && (b.employees.len() as u32) < b.target_staff && b.cash_minor > 3 * b.wage_minor)
            .collect();
        openings.sort_by_key(|b| (b.district != r.district, b.id));
        let openings: Vec<OpeningView> = openings
            .into_iter()
            .take(4)
            .map(|b| OpeningView { id: b.id, name: b.name.clone(), archetype: b.archetype.clone(), wage_uah: b.wage_minor as f64 / 100.0, district: b.district.clone() })
            .collect();

        let funding_asks: Vec<FundingView> = if r.cash_minor >= 10_000_000 {
            self.businesses
                .values()
                .filter(|b| b.open && b.owner != id && b.funding_ask.is_some())
                .take(3)
                .map(|b| {
                    let (amount, equity) = b.funding_ask.unwrap();
                    FundingView {
                        id: b.id,
                        name: b.name.clone(),
                        archetype: b.archetype.clone(),
                        owner: name_of(b.owner),
                        ask_uah: amount as f64 / 100.0,
                        equity_pct: equity * 100.0,
                        revenue_last_uah: b.revenue_last as f64 / 100.0,
                    }
                })
                .collect()
        } else {
            vec![]
        };

        let mut shops: Vec<&Business> = self.businesses.values().filter(|b| b.open && b.owner != id && !b.products.is_empty() && (b.district == r.district || b.city != r.city || Some(b.id) == r.employer)).collect();
        shops.sort_by(|a, b| (a.district != r.district).cmp(&(b.district != r.district)).then(b.reputation.partial_cmp(&a.reputation).unwrap()).then(a.id.cmp(&b.id)));
        let shops: Vec<ShopView> = shops
            .into_iter()
            .take(4)
            .map(|b| ShopView {
                id: b.id,
                name: b.name.clone(),
                archetype: b.archetype.clone(),
                district: b.district.clone(),
                reputation: b.reputation,
                products: b.products.iter().take(4).map(&product_view).collect(),
            })
            .collect();

        let mut legal: Vec<String> = vec![format!("Citizen of {}; lives in {}.", r.citizenship, r.city)];
        if let Some(p) = &r.permit {
            legal.push(format!("Residence permit in {} ({}, work {}), valid until {}.", p.country, p.kind, if p.allows_work { "allowed" } else { "not allowed" }, p.until.date_string()));
        }
        if let Some(u) = r.visitor_until {
            legal.push(format!("Staying as a visitor until {}: without a permit they must leave by then.", u.date_string()));
        }
        for v in r.visas.iter().filter(|v| v.until > now) {
            legal.push(format!("Visa for {} valid until {} ({} days a stay).", v.country, v.until.date_string(), v.stay_days));
        }
        for c in r.cases.iter().filter(|c| c.open) {
            legal.push(format!("Waiting for a decision on a {} application ({}), expected around {}.", c.kind, c.path, c.decide_at.date_string()));
        }
        if let Some(o) = r.offer.as_ref().filter(|o| o.until > now) {
            legal.push(format!("Holds a job offer from {} (valid until {}).", o.country, o.until.date_string()));
        }
        if let Some(city) = r.away_now(now) {
            legal.push(format!("Currently on a trip to {city}."));
        }

        ResidentView {
            options: None,
            lookup: None,
            society,
            sources: self.initiatives.source_ids(id,now),
            initiatives: self.initiatives.view(id,now),
            projects: self.projects.for_member(id).filter(|p| p.open()).cloned().collect(),
            expecting: self.expected_reports(id).into_iter().take(6).collect(),
            recalled: vec![],
            plans: self.agendas.get(&id).map(|a| a.active.clone()).unwrap_or_default(),
            id,
            name: r.name.clone(),
            age: r.age(now),
            date: now.date_string(),
            district: r.district.clone(),
            cash_uah: r.cash_minor as f64 / 100.0,
            job: r.profession.clone(),
            occupation: r.occupation.clone(),
            mood: r.body.mood,
            health: r.body.health,
            energy: r.body.energy,
            fitness: r.body.fitness,
            appearance: r.body.appearance,
            skill: r.skill,
            sex: r.sex,
            traits: r.traits,
            diary: r.diary[skip..].to_vec(),
            nearby,
            owns,
            followers: r.followers,
            following: r.following.len() as u32,
            inbox,
            feed,
            my_business,
            employer,
            openings,
            funding_asks,
            shops,
            city: r.city.clone(),
            citizenship: r.citizenship.clone(),
            languages: r.languages.iter().map(|(k, v)| (k.clone(), *v)).collect(),
            legal,
            knowledge: r.knowledge.clone(),
            destinations: vec![],
            move_plan: None,
            essence: r.portrait.as_ref().map(|p| p.essence.clone()).unwrap_or_default(),
            intelligence: r.portrait.as_ref().map(|p| p.mind.intelligence).unwrap_or(0.0),
            groups: {
                let mut g: Vec<String> = self.groups.values().filter(|x| x.members.contains(&id)).map(|x| format!("Member of \"{}\" (id {}, {}, {} members).", x.name, x.id, x.topic, x.members.len())).collect();
                let mut open: Vec<&Group> = self.groups.values().filter(|x| !x.members.contains(&id) && x.members.len() < 40 && self.society.may_join(id,x.id,now)).collect();
                open.sort_by(|a, b| b.members.len().cmp(&a.members.len()).then(a.id.cmp(&b.id)));
                if r.age(now) >= 14 && g.len() < 4 {
                    g.extend(open.into_iter().take(3).map(|x| format!("Open group you could join: \"{}\" (id {}, {}, {} members).", x.name, x.id, x.topic, x.members.len())));
                }
                g
            },
            situation: {
                let mut v = crate::calendar::lines(now, r.born);
                v.extend(crate::history::situation(now, self.home_city_name.is_empty() || r.city == self.home_city_name || r.citizenship == "UA" && r.city == r.home_city));
                v
            },
            finance: vec![],
            people,
            threads: thread_views,
            works: r
                .works
                .iter()
                .rev()
                .take(4)
                .map(|w| match w.published {
                    None => format!("In the making: {} \"{}\", {} months left.", crate::works::ru(&w.kind), w.title, w.months_left),
                    Some(p) => format!("Published {} \"{}\" ({}), quality {:.0}/100, earned {:.0} UAH so far.", crate::works::ru(&w.kind), w.title, p.date_string(), w.quality, w.income_minor as f64 / 100.0),
                })
                .collect(),
            market: if r.cash_minor < 2_000_000 || r.age(now) < 18 {
                vec![]
            } else {
                let tk = crate::exchange::tickers(self);
                let mut open: Vec<&Business> = self.businesses.values().filter(|b| b.open && b.owner != id).collect();
                open.sort_by(|a, b| crate::exchange::price_minor(b).cmp(&crate::exchange::price_minor(a)).then(a.id.cmp(&b.id)));
                open.iter()
                    .filter(|b| b.float_pct > 0.0 || b.stakes.contains_key(&id))
                    .take(6)
                    .map(|b| {
                        let held = (b.stakes.get(&id).copied().unwrap_or(0.0) as f64 * crate::exchange::SHARES).round() as u32;
                        format!(
                            "{} {} (id {}): {:.2} UAH a share, free float {:.1}% of the company (shares for sale){}",
                            tk[&b.id],
                            b.name,
                            b.id,
                            crate::exchange::price_minor(b) as f64 / 100.0,
                            b.float_pct * 100.0,
                            if held > 0 { format!(", you hold {held} shares") } else { String::new() }
                        )
                    })
                    .collect()
            },
            law_lines: {
                let mut l: Vec<String> = r.record.iter().rev().take(3).map(|o| format!("Convicted of {} in {}{}.", crate::law::ru(&o.kind), o.at.date_string(), if o.prison_months > 0 { format!(", {} months in prison", o.prison_months) } else { format!(", fined {:.0} UAH", o.fine_minor as f64 / 100.0) })).collect();
                if !r.unsolved.is_empty() {
                    l.push(format!("{} crime(s) nobody has discovered yet.", r.unsolved.len()));
                }
                l
            },
            health_lines: r
                .conditions
                .iter()
                .map(|c| format!("{} ({}), since {}, {}.", crate::health::kind(&c.kind).map(|k| k.ru).unwrap_or(&c.kind), crate::health::severity_ru(c.severity), c.since.date_string(), if crate::health::treated(c, now) { "under treatment" } else { "not treated" }))
                .collect(),
            family: {
                let mut f = vec![];
                let kids: Vec<String> = r.children.iter().filter_map(|k| self.residents.get(k)).filter(|k| k.alive).map(|k| format!("{} (id {}, {})", k.name, k.id, k.age(now))).collect();
                if !kids.is_empty() {
                    f.push(format!("Children: {}.", kids.join(", ")));
                }
                if let Some((due, _)) = r.pregnant {
                    f.push(format!("Expecting a baby around {}.", due.date_string()));
                }
                if r.family_plan != FamilyPlan::Neutral {
                    f.push(format!("Wants about children: {}.", if r.family_plan == FamilyPlan::Want { "to have them" } else { "to wait" }));
                }
                f
            },
            career: {
                let mut c = vec![];
                if r.degree_level > 0 {
                    c.push(format!("Education: {} ({}).", crate::education::level_ru(r.degree_level), r.degree_program));
                }
                if let Some(s) = &r.studying {
                    c.push(crate::education::study_line(s));
                }
                if let Some(since) = r.job_since {
                    c.push(format!("In the current job since {}.", since.date_string()));
                }
                c
            },
            bank: {
                let mut b = vec![];
                if r.deposit_minor > 0 {
                    b.push(format!("Deposit: {:.0} UAH at {:.0}% a year.", r.deposit_minor as f64 / 100.0, crate::bank::DEPOSIT_APR * 100.0));
                }
                for l in &r.loans {
                    b.push(format!("Loan #{} ({}): owes {:.0} UAH, pays {:.0} UAH a month, {} months left{}.", l.id, l.kind, l.principal_minor as f64 / 100.0, l.payment_minor as f64 / 100.0, l.months_left, if l.missed > 0 { format!(", {} payments missed", l.missed) } else { String::new() }));
                }
                if !r.loans.is_empty() || r.life.defaults > 0 {
                    b.push(format!("Credit score {:.0}/100.", r.credit));
                }
                if r.owns_home {
                    b.push("Owns the flat they live in.".to_string());
                }
                b
            },
            assets: {
                let mut v: Vec<String> = vec![];
                for p in &r.properties {
                    let tenant = if p.rent_minor > 0 { if p.vacant_months > 0 { format!(", let at {:.0} UAH a month but empty now", p.rent_minor as f64 / 100.0) } else { format!(", let at {:.0} UAH a month", p.rent_minor as f64 / 100.0) } } else { ", not let".to_string() };
                    let debt = p.loan.and_then(|l| r.loans.iter().find(|x| x.id == l)).map(|l| format!(", mortgage {:.0} UAH left", l.principal_minor as f64 / 100.0)).unwrap_or_default();
                    v.push(format!("Property #{}: {} in {} ({}), {:.0} m2, worth {:.0} UAH{tenant}{debt}.", p.id, p.kind, p.district, p.city, p.area_m2, p.value_minor as f64 / 100.0));
                }
                for c in &r.vehicles {
                    let debt = c.loan.and_then(|l| r.loans.iter().find(|x| x.id == l)).map(|l| format!(", {:.0} UAH of loan left", l.principal_minor as f64 / 100.0)).unwrap_or_default();
                    v.push(format!("Car #{}: {} {} ({}), {} km, condition {:.0}%, worth {:.0} UAH{}{debt}.", c.id, c.name, if c.bought_new { "bought new" } else { "bought used" }, c.model_year, c.km, c.condition * 100.0, c.value_minor as f64 / 100.0, if c.insured { "" } else { ", NOT insured" }));
                }
                v
            },
            relationship: if r.age(now) < 18 {
                String::new()
            } else {
                match (r.marital, r.partner.and_then(|p| self.residents.get(&p))) {
                    (Marital::Dating, Some(p)) => format!("In a relationship with {} (id {}) since {}.", p.name, p.id, r.partner_since.map(|s| s.date_string()).unwrap_or_default()),
                    (Marital::Married, Some(p)) => format!("Married to {} (id {}).", p.name, p.id),
                    (Marital::Divorced, _) => "Divorced and single.".to_string(),
                    (Marital::Widowed, _) => "Widowed.".to_string(),
                    _ => "Single.".to_string(),
                }
            },
        }
    }

    /// Fingerprint of the whole state, for determinism tests and experiment bookkeeping.
    pub fn digest(&self) -> u64 {
        let original = fnv1a(
            &serde_json::to_vec(&(
                self.seed,
                &self.residents,
                &self.businesses,
                &self.posts,
                &self.groups,
                self.last_group,
                &self.agendas,
                &self.initiatives,
                &self.initiative_plans,
                &self.discovery,
                &self.projects,
                &self.society,
                &self.paths,
            ))
            .expect("world serializes"),
        );
        if self.pilots.is_empty() { return original; }
        mix(original, fnv1a(&serde_json::to_vec(&self.pilots).expect("pilot ledger serializes")))
    }

    pub fn alive_ids(&self) -> Vec<ResidentId> {
        self.residents.values().filter(|r| r.alive).map(|r| r.id).collect()
    }
}

#[cfg(test)]
mod liquidation_checks {
    use super::*;

    #[test]
    fn cumulative_credit_checked_before_recording_multi_firm_death() {
        let mut world = World::default();
        let birth = serde_json::json!({"type":"born","id":1,"name":"Test","sex":"male","born":-1000,
            "traits":{"openness":0.5,"conscientiousness":0.5,"extraversion":0.5,"agreeableness":0.5,"neuroticism":0.5},
            "body":{"health":80.0,"energy":80.0,"fitness":80.0,"appearance":80.0,"mood":80.0},
            "skill":40.0,"district":"test","profession":null,"wage_minor":0,"cash_minor":0,"owns_home":false,"lifestyle":"standard"});
        world.apply(SimTime(0), &serde_json::from_value(birth).unwrap());
        for id in 1..=2 {
            world.apply_delta(SimTime(0),1,&Delta::FoundBusiness {id, name:format!("Test {id}"),archetype:"consulting".into(),pitch:"".into(),city:"kyiv".into(),district:"pecherskyi".into(),fit:0.9,capital_minor:75,target_staff:1,wage_minor:0});
        }
        world.residents.get_mut(&1).unwrap().cash_minor=i64::MAX-100;
        assert!(world.businesses.values().all(|b|world.checked_liquidation(b).is_some()));
        assert!(!world.death_liquidations_fit(1,SimTime(1)));
        world.residents.get_mut(&1).unwrap().cash_minor=i64::MAX-150;
        assert!(world.death_liquidations_fit(1,SimTime(1)));
    }
}
