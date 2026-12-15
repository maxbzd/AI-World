//! The digest is a separate, on-demand projection. Neither the headline cap nor
//! the live buffer is a complete history. Never return raw events or actors.
use crate::{adapter::format_time, events_db};
use aiworld_core::{
    business::pilot,
    discovery,
    events::Event,
    initiatives as ideas,
    model::{Delta, Primitive, ResolvedAction},
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, ensure};
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Clone, Copy, Eq, PartialEq, Ord, PartialOrd)]
enum Key {
    Idea(u32),
    Firm(u32),
}

#[derive(Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
enum Fact {
    Published,
    Registered,
    Reviewed,
    Withdrawn,
    Adopted,
    Workshop,
    Ticket,
    Stopped,
    Offer,
    Opened,
    Product,
    Price,
    Purchase,
    Closed,
    PriorLoss,
    PriorProfit,
    Loss,
    Profit,
}
use Fact::*;

impl Fact {
    fn context(self) -> bool {
        matches!(self, PriorLoss | PriorProfit)
    }
    fn weight(self) -> u32 {
        match self {
            Closed | Stopped | Withdrawn => 60,
            Adopted | Ticket | Loss | Profit => 51,
            Workshop => 42,
            Reviewed => 34,
            Opened | Product | Published => 23,
            Registered | Price | Offer => 10,
            // Routine purchases corroborate reach, but alone are not a change.
            Purchase | PriorLoss | PriorProfit => 0,
        }
    }
}

#[derive(Clone, Copy, Ord, PartialOrd, Eq, PartialEq)]
struct Stamp {
    at: SimTime,
    seq: i64,
}

#[derive(Default)]
struct Story {
    sources: BTreeSet<(Stamp, Fact, Option<u32>)>,
    adopters: BTreeSet<u32>,
    attendees: BTreeSet<u32>,
    buyers: BTreeSet<u32>,
    paid: BTreeSet<u32>,
    skill: BTreeMap<u32, f32>,
}

impl Story {
    // Only a measured delta in the same resolved adoption, for the same person,
    // time and field. Do not report a person's skill or the text of a lesson.
    fn adopt(&mut self, stamp: Stamp, who: u32, field: &str, action: &ResolvedAction) {
        if !self.adopters.insert(who) {
            return;
        }
        self.add(stamp, Adopted);
        let mut observations = action.effects.iter().filter_map(|(actor, delta)| {
            let Delta::Life { record } = delta else {
                return None;
            };
            let aiworld_core::life::Change::Session {
                entry,
                skill: Some(_),
                ..
            } = record.as_ref()
            else {
                return None;
            };
            (*actor == who
                && entry.at == stamp.at
                && entry.activity == "experience"
                && entry.subject == field
                && entry.change.is_finite())
            .then_some(entry.change)
        });
        if let (Some(change), None) = (observations.next(), observations.next()) {
            self.skill.insert(who, change);
        }
    }

    fn add(&mut self, at: Stamp, fact: Fact) {
        self.sources.insert((at, fact, None));
    }

    // Score evidence, not the number of posts. Distinct observed days measure
    // persistence of evidence, not the time over which a benefit was enjoyed.
    fn rank(&self) -> Option<(u32, Stamp)> {
        let mut kinds = BTreeSet::new();
        let mut dates = BTreeSet::new();
        let mut last = None;
        for &(stamp, fact, _) in &self.sources {
            if !fact.context() {
                kinds.insert(fact);
                dates.insert(stamp.at.0.div_euclid(MIN_PER_DAY));
                last = Some(stamp);
            }
        }
        let depth = kinds.iter().map(|f| f.weight()).max()?;
        if depth == 0 {
            return None;
        }
        let reach = self
            .adopters
            .iter()
            .chain(&self.attendees)
            .chain(&self.buyers)
            .chain(&self.paid)
            .collect::<BTreeSet<_>>()
            .len();
        let new = kinds
            .iter()
            .any(|f| matches!(f, Published | Opened | Product | Workshop));
        let confidence = (kinds.len() - 1).min(3) as u32 * 2;
        let persistence = (dates.len() - 1).min(6) as u32;
        let score = depth + reach.min(25) as u32 + persistence + confidence + 4 * u32::from(new);
        Some((score, last?))
    }

    fn render(&self, world: &World, key: Key) -> Value {
        let (kind, id, title) = match key {
            Key::Idea(id) => ("idea", id, &world.initiatives.items[&id].card.title),
            Key::Firm(id) => ("firm", id, &world.businesses[&id].name),
        };
        let sources: Vec<_> = self
            .sources
            .iter()
            .map(|(stamp, fact, product)| {
                json!({"seq": stamp.seq.to_string(), "date": format_time(stamp.at.0),
                "fact": fact, "product": product})
            })
            .collect();
        // Small groups: show the reach only, never a single participant's result.
        let skill = (self.skill.len() >= 3).then(|| {
            json!({
                "measured": self.skill.len(),
                "up": self.skill.values().filter(|v| **v > 0.0).count(),
                "down": self.skill.values().filter(|v| **v < 0.0).count()
            })
        });
        let track = match key {
            Key::Idea(id) => Some(world.initiatives.items[&id].card.track),
            Key::Firm(_) => None,
        };
        json!({"kind":kind, "id":id, "title":title, "track":track, "skill":skill, "sources":sources,
            "adopters":self.adopters.len(), "attendees":self.attendees.len(),
            "buyers":self.buyers.len(), "paid":self.paid.len()})
    }
}

struct Digest<'a> {
    world: &'a World,
    from: SimTime,
    stories: BTreeMap<Key, Story>,
    accounts: BTreeMap<u32, (Stamp, i64)>,
}

impl<'a> Digest<'a> {
    fn new(world: &'a World, days: u8) -> Self {
        let today = SimTime(world.now.0 - world.now.minute_of_day());
        let from = today.plus_days(1 - i64::from(days)).max(world.start);
        Self {
            world,
            from,
            stories: BTreeMap::new(),
            accounts: BTreeMap::new(),
        }
    }

    fn idea(&mut self, id: u32, stamp: Stamp) -> Option<&mut Story> {
        let card = &self.world.initiatives.items.get(&id)?.card;
        if card.id != id
            || card.stage != ideas::Stage::Published
            || card.created > card.updated
            || card.updated > stamp.at
        {
            return None;
        }
        Some(self.stories.entry(Key::Idea(id)).or_default())
    }

    fn firm(&mut self, id: u32, stamp: Stamp) -> Option<&mut Story> {
        let b = self.world.businesses.get(&id)?;
        if b.id != id || b.founded > stamp.at || b.closed.is_some_and(|end| end < stamp.at) {
            return None;
        }
        Some(self.stories.entry(Key::Firm(id)).or_default())
    }

    // Require a matching successful transition. Descriptive strings, failed
    // attempts, personal notes and social engagement are never evidence.
    fn action(&mut self, stamp: Stamp, who: u32, a: &ResolvedAction) {
        let w = self.world;
        if !a.ok || !w.residents.contains_key(&who) {
            return;
        }
        for (actor, delta) in &a.effects {
            if *actor != who {
                continue;
            }
            match (&a.primitive, delta) {
                (Primitive::Initiative { action }, Delta::Initiative { record }) => {
                    match (action, record.as_ref()) {
                        (ideas::Action::Publish { id, .. }, ideas::Record::Save { card, .. })
                            if *id == card.id
                                && card.stage == ideas::Stage::Published
                                && card.updated == stamp.at
                                && card.owner == who
                                && w.initiatives.items.get(id).is_some_and(|i| {
                                    i.card.updated == stamp.at && i.card.owner == who
                                }) =>
                        {
                            if let Some(s) = self.idea(*id, stamp) {
                                s.add(stamp, Published);
                            }
                        }
                        (ideas::Action::Adopt { id }, ideas::Record::Use { id: actual })
                            if id == actual && w.initiatives.used(who, *id) =>
                        {
                            if let Some(s) = self.idea(*id, stamp) {
                                let c = &w.initiatives.items[id].card;
                                if c.owner != who && c.partner != Some(who) {
                                    s.adopt(stamp, who, &c.field, a);
                                }
                            }
                        }
                        _ => {}
                    }
                }
                (Primitive::Discovery { action }, Delta::Discovery { event }) => {
                    // No soundness, verdict, researcher ID or debit leaves the server.
                    if !w.discovery.events().contains(event) {
                        continue;
                    }
                    let (id, fact) = match *action {
                        discovery::Action::Register { id, .. } => (id, Registered),
                        discovery::Action::Review { id, .. } => (id, Reviewed),
                        discovery::Action::Withdraw { id } => (id, Withdrawn),
                    };
                    let v = w.discovery.view(who, w.now);
                    if let Some(found) = v.findings.get(&id) {
                        let matches_record = match fact {
                            Registered => found.registered == stamp.at && found.paper.owner == who,
                            Reviewed => found.my_review.is_some_and(|(at, _, _)| at == stamp.at),
                            Withdrawn => {
                                found.withdrawn == Some(stamp.at)
                                    && (found.paper.owner == who
                                        || found.paper.partner == Some(who))
                            }
                            _ => false,
                        };
                        if matches_record && let Some(s) = self.idea(id, stamp) {
                            s.add(stamp, fact);
                        }
                    }
                }
                (Primitive::StartBusiness { .. }, Delta::FoundBusiness { id, .. })
                    if w.businesses.get(id).is_some_and(|b| b.founded == stamp.at) =>
                {
                    if let Some(s) = self.firm(*id, stamp) {
                        s.add(stamp, Opened);
                    }
                }
                (Primitive::CloseBusiness { business }, Delta::CloseBiz { id })
                    if id == business =>
                {
                    self.closed(stamp, *id)
                }
                (
                    Primitive::SeekFunding { business, .. },
                    Delta::FundingAsk {
                        id, amount_minor, ..
                    },
                ) if business == id && *amount_minor > 0 => {
                    if let Some(s) = self.firm(*id, stamp) {
                        s.add(stamp, Offer);
                    }
                }
                (
                    Primitive::AddProduct { business, .. },
                    Delta::AddProduct {
                        business: b, id, ..
                    },
                )
                | (
                    Primitive::SetPrice { business, .. },
                    Delta::SetPrice {
                        business: b,
                        product: id,
                        ..
                    },
                ) if business == b
                    && w.businesses
                        .get(b)
                        .is_some_and(|f| f.products.iter().any(|p| p.id == *id)) =>
                {
                    let fact = if matches!(delta, Delta::SetPrice { .. }) {
                        Price
                    } else {
                        Product
                    };
                    if let Some(s) = self.firm(*b, stamp) {
                        s.sources.insert((stamp, fact, Some(*id)));
                    }
                }
                (
                    Primitive::Buy { seller, .. },
                    Delta::Sale {
                        business,
                        amount_minor,
                    },
                ) if *amount_minor > 0
                    && seller.is_none_or(|id| id == *business)
                    && a.effects.contains(&(
                        who,
                        Delta::Cash {
                            amount: -*amount_minor,
                        },
                    )) =>
                {
                    // There is no product ID on a Sale. Do not infer one from the price.
                    if let Some(s) = self.firm(*business, stamp) {
                        s.buyers.insert(who);
                        s.add(stamp, Purchase);
                    }
                }
                _ => {}
            }
        }
    }

    fn closed(&mut self, stamp: Stamp, id: u32) {
        if self
            .world
            .businesses
            .get(&id)
            .is_some_and(|f| f.closed == Some(stamp.at))
            && let Some(s) = self.firm(id, stamp)
        {
            s.add(stamp, Closed);
        }
    }

    fn pilot(&mut self, stamp: Stamp, who: u32, business: u32, record: &pilot::Record) {
        let Some(trial) = self.world.pilots.get(business) else {
            return;
        };
        if !self.world.businesses.contains_key(&business)
            || !self.world.residents.contains_key(&who)
            || stamp.at < trial.started
            || trial.stopped.is_some_and(|stop| stop < stamp.at)
        {
            return;
        }
        let fact = match record {
            pilot::Record::Launch { terms }
                if terms == &trial.terms && who == terms.owner && stamp.at == trial.started =>
            {
                Workshop
            }
            pilot::Record::Stop if who == trial.terms.owner && trial.stopped == Some(stamp.at) => {
                Stopped
            }
            pilot::Record::Sale {
                price_minor,
                commission_minor,
                tax_minor,
            } if who != trial.terms.owner
                && *price_minor == trial.terms.price_minor
                && *commission_minor == trial.terms.commission_minor
                && *tax_minor == trial.terms.tax_minor
                && trial.answered(who)
                && trial.sold > 0 =>
            {
                Ticket
            }
            _ => return,
        };
        if let Some(s) = self.idea(trial.terms.idea, stamp) {
            if fact != Ticket || s.attendees.insert(who) {
                s.add(stamp, fact);
            }
        }
    }

    fn observe(&mut self, stamp: Stamp, event: Event) {
        if stamp.at > self.world.now {
            return;
        }
        if let Event::BusinessMonthly {
            id,
            profit_minor,
            wages,
            ..
        } = event
        {
            let Some((prev, before)) = self.accounts.insert(id, (stamp, profit_minor)) else {
                return;
            };
            if stamp.at < self.from || prev.at >= stamp.at {
                return;
            }
            let (prior, now) = if before < 0 && profit_minor > 0 {
                (PriorLoss, Profit)
            } else if before > 0 && profit_minor < 0 {
                (PriorProfit, Loss)
            } else {
                return;
            };
            if let Some(s) = self.firm(id, stamp) {
                s.add(prev, prior);
                s.add(stamp, now);
                s.paid
                    .extend(wages.iter().filter(|(_, n)| *n > 0).map(|(who, _)| *who));
            }
            return;
        }
        if stamp.at < self.from {
            return;
        }
        match event {
            Event::ActionResolved { id, actions, .. } => {
                for a in &actions {
                    self.action(stamp, id, a);
                }
            }
            Event::Effects { id, effects, .. } => {
                for (actor, delta) in effects {
                    if actor == id
                        && let Delta::Pilot { business, record } = delta
                    {
                        self.pilot(stamp, actor, business, &record);
                    }
                }
            }
            Event::BusinessClosed { id, .. } => self.closed(stamp, id),
            _ => {}
        }
    }

    fn cards(&self) -> Vec<Value> {
        let mut ranked: Vec<_> = self
            .stories
            .iter()
            .filter_map(|(key, story)| story.rank().map(|rank| (std::cmp::Reverse(rank), *key)))
            .collect();
        ranked.sort_unstable();
        // A busy month of successful adoptions can otherwise hide every
        // closure or reversal. Preserve one, without bumping a sixth story.
        if let Some(first) = ranked.iter().position(|(_, key)| {
            self.stories[key]
                .sources
                .iter()
                .any(|(_, fact, _)| matches!(fact, Withdrawn | Stopped | Closed | Loss))
        }) && first >= 5
        {
            ranked.swap(4, first);
        }
        ranked
            .into_iter()
            .take(5)
            .map(|(_, key)| self.stories[&key].render(self.world, key))
            .collect()
    }
}

pub(super) fn read(world: &World, db: &Path, days: u8, world_id: Option<&str>) -> Result<Value> {
    let mut digest = Digest::new(world, days);
    let c = events_db::open(db)?;
    // Timestamps need not increase with seq. Include a preceding monthly
    // statement solely as a labelled comparator, never as a current change.
    let mut query = c.prepare(
        "SELECT seq,t,kind,payload FROM events
        WHERE t<=?1 AND ((t>=?2 AND kind IN ('action_resolved','effects','business_closed'))
        OR (t>=?3 AND kind='business_monthly')) ORDER BY seq",
    )?;
    let mut rows = query.query((world.now.0, digest.from.0, digest.from.plus_days(-32).0))?;
    while let Some(row) = rows.next()? {
        let stamp = Stamp {
            seq: row.get(0)?,
            at: SimTime(row.get(1)?),
        };
        let event: Event = serde_json::from_str(row.get_ref(3)?.as_str()?)?;
        ensure!(stamp.seq > 0 && event.kind() == row.get_ref(2)?.as_str()?);
        digest.observe(stamp, event);
    }
    Ok(
        json!({"days":days, "start":format_time(digest.from.0), "end":format_time(world.now.0),
        "now_minutes":world.now.0, "world_id":world_id, "seed":world.seed.to_string(),
        "cards":digest.cards()}),
    )
}

#[cfg(test)]
mod tests;
