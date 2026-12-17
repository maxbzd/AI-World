//! Local, opt-in creator memberships. One R6 journal; no virtual wallets,
//! synthetic logins, background collection or external deliveries.
mod desk;
mod view;
pub use desk::{Access, Desk, Outcome, Receipt};

use crate::{
    events::Event,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const PERIOD: i64 = 28 * MIN_PER_DAY;
const MAX: i64 = 100_000_000;
const SAFE: i64 = (1_i64 << 53) - 1;
type Seq = i64;
type Person = u32;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Patreon,
    Substack,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Tier {
    Free,
    Member,
    Patron,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Document {
    pub world_id: String,
    pub id: Seq,
    pub version: u32,
    pub source_seq: Seq,
}

/// The separate library assembly installs a current, author-checked #105
/// article resolver here. Standalone denies all cross-module attachments.
fn reusable(_w: &World, _channel: &Channel, _document: &Document, _at: SimTime) -> bool {
    false
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Open {
        service: Service,
        name: String,
        member_minor: i64,
        patron_minor: i64,
    },
    Promise {
        title: String,
        tier: Tier,
        due_minute: i64,
    },
    Publish {
        issue: Seq,
        body: String,
        document: Option<Document>,
    },
    Withdraw {
        issue: Seq,
    },
    Join {
        tier: Tier,
    },
    Upgrade {
        period: Seq,
        tier: Tier,
    },
    Next {
        period: Seq,
        tier: Tier,
    },
    Cancel {
        period: Seq,
    },
    Renew {
        period: Seq,
    },
    Tip {
        amount_minor: i64,
    },
    Refund {
        payment: Seq,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub expected_revision: Seq,
    pub expected_minute: i64,
    pub actor: Person,
    /// None for creating a channel; otherwise the exact Open event.
    pub channel: Option<Seq>,
    /// Total the sender agrees to pay in this step, including a reversal.
    pub quote_minor: i64,
    pub action: Action,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Posting {
    pub transaction_id: Seq,
    pub payer: Person,
    pub recipient: Person,
    pub amount_minor: i64,
    pub fee_minor: i64,
    pub currency: String,
    /// A period/one-off receipt, not an R6 sponsorship or a store subscription.
    pub basis_ref: Seq,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u8,
    seq: Seq,
    request: Request,
    posting: Option<Posting>,
    // Each paid entry names a specific promised issue.
    promise: Option<Seq>,
}
#[derive(Clone, Debug, Serialize)]
struct Channel {
    author: Person,
    service: Service,
    name: String,
    member_minor: i64,
    patron_minor: i64,
    issues: BTreeMap<Seq, Issue>,
    // Reader -> most recent period, not an account.
    latest: BTreeMap<Person, Seq>,
    payments: BTreeMap<Seq, Payment>,
}
#[derive(Clone, Debug, Serialize)]
struct Issue {
    title: String,
    tier: Tier,
    due: i64,
    published: Option<Release>,
    withdrawn: bool,
}
#[derive(Clone, Debug, Serialize)]
struct Release {
    seq: Seq,
    minute: i64,
    body: String,
    document: Option<Document>,
    // Local newsletter delivery is a reference. Never store the body per reader.
    addressed: BTreeSet<Person>,
}
#[derive(Clone, Debug, Serialize)]
struct Payment {
    reader: Person,
    total: i64,
    refunded: Option<Seq>,
    period: Option<Period>,
}
#[derive(Clone, Debug, Serialize)]
struct Period {
    until: i64,
    tier: Tier,
    next: Option<Tier>,
    promised: BTreeSet<Seq>,
}
#[derive(Clone, Debug, Default, Serialize)]
pub(crate) struct Book {
    channels: BTreeMap<Seq, Channel>,
    processed: BTreeMap<String, Seq>,
    last_minute: i64,
}
impl Book {
    pub(crate) fn is_empty(&self) -> bool {
        self.processed.is_empty()
    }
}
impl Issue {
    fn fulfilled(&self, w: &World, channel: &Channel, at: SimTime, until: i64) -> bool {
        !self.withdrawn
            && self.published.as_ref().is_some_and(|x| {
                x.minute < until
                    && x.document
                        .as_ref()
                        .is_none_or(|d| reusable(w, channel, d, at))
            })
    }
}
impl Channel {
    fn price(&self, t: Tier) -> i64 {
        match t {
            Tier::Free => 0,
            Tier::Member => self.member_minor,
            Tier::Patron => self.patron_minor,
        }
    }
    fn latest(&self, r: Person) -> Option<(Seq, &Period)> {
        let id = *self.latest.get(&r)?;
        let p = self.payments.get(&id)?;
        if p.refunded.is_some() {
            return None;
        }
        Some((id, p.period.as_ref()?))
    }
    fn active(&self, r: Person, t: i64) -> Option<&Period> {
        self.latest(r).map(|(_, p)| p).filter(|p| p.until > t)
    }
    fn promised(&self, w: &World, tier: Tier, now: i64, end: i64) -> Result<Seq> {
        // A missing paid release is not a permission to keep selling it.
        ensure!(
            !self.payments.values().any(|p| p.refunded.is_none()
                && p.period
                    .as_ref()
                    .is_some_and(|m| m.promised.iter().any(|id| {
                        let i = &self.issues[id];
                        (i.due <= now || i.published.is_some())
                            && !i.fulfilled(w, self, SimTime(now), m.until)
                    }))),
            "unresolved obligation"
        );
        self.issues
            .iter()
            .filter(|(_, i)| {
                !i.withdrawn
                    && i.published.is_none()
                    && i.tier != Tier::Free
                    && i.tier == tier
                    && i.due > now
                    && i.due < end
            })
            .min_by_key(|(id, i)| (i.due, **id))
            .map(|(&k, _)| k)
            .ok_or_else(|| anyhow::anyhow!("no eligible release"))
    }
}
fn active(w: &World, r: Person, at: SimTime) -> bool {
    w.residents.get(&r).is_some_and(|p| eligible(p, at))
}
fn eligible(p: &crate::world::Resident, at: SimTime) -> bool {
    !p.real && p.age(at) >= 18 && crate::life::available(p, at)
}
fn text(s: &str, n: usize) -> bool {
    !s.trim().is_empty()
        && s.len() <= n
        && !s.chars().any(|c| {
            c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}
fn token(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"-_:.".contains(&c))
}

/// Ceiling once per accepted increase. No full new cycle during an existing one.
pub fn difference(old_minor: i64, new_minor: i64, left: i64) -> Option<i64> {
    if !(0..new_minor).contains(&old_minor) || new_minor > MAX || !(1..=PERIOD).contains(&left) {
        return None;
    }
    Some(((new_minor - old_minor) * left + PERIOD - 1) / PERIOD)
}

fn prepare(w: &World, t: SimTime, seq: Seq, r: &Request) -> Result<Record> {
    let book = &w.support;
    let a = r.actor;
    ensure!(
        (1..=SAFE).contains(&seq)
            && r.expected_revision == seq - 1
            && t.0 == r.expected_minute
            && t.0 >= book.last_minute
            && t.0 <= SimTime::from_ymd(9999, 12, 31).0 - PERIOD,
        "stale"
    );
    ensure!(
        token(&r.world_id) && token(&r.request_id) && !book.processed.contains_key(&r.request_id),
        "invalid request"
    );
    ensure!(active(w, a, t), "unavailable");
    // These are instant owner interventions, not paid viewing or free reading time.
    // Still reject an overlapping active R6 session or a booking at this instant.
    ensure!(
        !w.paths
            .get(&a)
            .is_some_and(|p| p.booking.as_ref().is_some_and(|b| b.when == t)
                || p.history
                    .iter()
                    .any(|e| e.at <= t && t.0 - e.at.0 < e.minutes)),
        "busy"
    );
    let mut promise = None;
    let mut posting = None;
    use Action::*;
    if let Open {
        service,
        name,
        member_minor,
        patron_minor,
    } = &r.action
    {
        ensure!(
            r.channel.is_none()
                && text(name, 120)
                && *member_minor > 0
                && member_minor < patron_minor
                && *patron_minor <= MAX,
            "invalid terms"
        );
        ensure!(
            !book
                .channels
                .values()
                .any(|c| c.author == a && c.service == *service),
            "already open"
        );
    } else {
        let c = r
            .channel
            .and_then(|id| book.channels.get(&id))
            .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
        ensure!(
            active(w, c.author, t) || matches!(r.action, Cancel { .. }),
            "unavailable"
        );
        let owner = c.author == a;
        let current = |period: Seq| -> Result<&Period> {
            let (id, m) = c.latest(a).ok_or_else(|| anyhow::anyhow!("unavailable"))?;
            ensure!(!owner && id == period, "unavailable");
            Ok(m)
        };
        let mut amount = 0;
        let mut to = c.author;
        let mut basis = seq;
        match &r.action {
            Open { .. } => unreachable!(),
            Promise {
                title, due_minute, ..
            } => {
                ensure!(
                    owner && text(title, 160) && *due_minute > t.0 && *due_minute <= t.0 + PERIOD,
                    "invalid promise"
                );
                ensure!(
                    c.issues
                        .values()
                        .filter(|i| !i.withdrawn && i.published.is_none())
                        .count()
                        < 64,
                    "full calendar"
                );
            }
            Publish {
                issue,
                body,
                document,
            } => {
                ensure!(owner && text(body, 4096), "unavailable");
                ensure!(
                    c.issues
                        .get(issue)
                        .is_some_and(|i| i.published.is_none() && !i.withdrawn),
                    "unavailable"
                );
                if let Some(d) = document {
                    ensure!(
                        d.world_id == r.world_id
                            && d.id > 0
                            && d.source_seq < seq
                            && d.source_seq >= d.id
                            && d.version > 0
                            && reusable(w, c, d, t),
                        "unavailable"
                    );
                }
            }
            Withdraw { issue } => {
                ensure!(
                    owner
                        && c.issues
                            .get(issue)
                            .is_some_and(|i| i.published.is_some() && !i.withdrawn),
                    "unavailable"
                );
            }
            Join { .. } | Renew { .. } => {
                ensure!(!owner, "unavailable");
                let tier = match r.action {
                    Join { tier } => {
                        ensure!(
                            c.latest(a)
                                .is_none_or(|(_, m)| m.until <= t.0 && m.next.is_none()),
                            "existing membership"
                        );
                        tier
                    }
                    Renew { period } => {
                        let m = current(period)?;
                        ensure!(m.until <= t.0, "already covered");
                        m.next.ok_or_else(|| anyhow::anyhow!("cancelled"))?
                    }
                    _ => unreachable!(),
                };
                amount = c.price(tier);
                if amount > 0 {
                    promise = Some(c.promised(w, tier, t.0, t.0 + PERIOD)?);
                }
            }
            Upgrade { period, tier } => {
                let m = current(*period)?;
                ensure!(
                    m.until > t.0 && *tier > m.tier && m.next == Some(m.tier),
                    "not upgradeable"
                );
                amount = difference(c.price(m.tier), c.price(*tier), m.until - t.0)
                    .ok_or_else(|| anyhow::anyhow!("invalid quote"))?;
                promise = Some(c.promised(w, *tier, t.0, m.until)?);
                basis = *period;
            }
            Next { period, tier } => {
                let m = current(*period)?;
                ensure!(*tier <= m.tier && m.next != Some(*tier), "invalid change");
            }
            Cancel { period } => {
                ensure!(current(*period)?.next.is_some(), "already cancelled");
            }
            Tip { amount_minor } => {
                ensure!(
                    !owner && c.service == Service::Patreon && (1..=MAX).contains(amount_minor),
                    "invalid support"
                );
                amount = *amount_minor;
            }
            Refund { payment } => {
                ensure!(owner, "unavailable");
                let p = c
                    .payments
                    .get(payment)
                    .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
                ensure!(
                    p.refunded.is_none() && p.total > 0 && active(w, p.reader, t),
                    "unavailable"
                );
                amount = p.total;
                to = p.reader;
                basis = *payment;
            }
        }
        if amount != 0 {
            ensure!(
                a != to && w.residents[&a].cash_minor >= amount,
                "insufficient funds"
            );
            ensure!(
                w.residents[&to].cash_minor.checked_add(amount).is_some(),
                "balance overflow"
            );
            posting = Some(Posting {
                transaction_id: seq,
                payer: a,
                recipient: to,
                amount_minor: amount,
                fee_minor: 0,
                currency: "UAH".into(),
                basis_ref: basis,
            });
        }
    }
    ensure!(
        r.quote_minor == posting.as_ref().map_or(0, |p| p.amount_minor),
        "price changed"
    );
    Ok(Record {
        seq,
        payload_version: 1,
        request: r.clone(),
        promise,
        posting,
    })
}

impl Record {
    pub(crate) fn check(&self, w: &World, seq: Seq, t: SimTime) -> Result<()> {
        ensure!(
            &prepare(w, t, seq, &self.request)? == self,
            "bad support receipt"
        );
        Ok(())
    }

    /// Called only by the normal event fold. Revalidate before touching
    /// balances even for raw, hand-constructed World::apply invocations.
    pub(crate) fn apply(&self, w: &mut World, t: SimTime) {
        if self.check(w, self.seq, t).is_err() {
            return;
        }
        let b = &mut w.support;
        let r = &self.request;
        let a = r.actor;
        let id = self.seq;
        if let Some(p) = &self.posting {
            w.residents.get_mut(&p.payer).unwrap().cash_minor -= p.amount_minor;
            let receiver = w.residents.get_mut(&p.recipient).unwrap();
            receiver.cash_minor += p.amount_minor;
            receiver.life.peak_cash = receiver.life.peak_cash.max(receiver.cash_minor);
        }
        b.last_minute = t.0;
        b.processed.insert(r.request_id.clone(), id);
        use Action::*;
        if let Open {
            service,
            name,
            member_minor,
            patron_minor,
        } = &r.action
        {
            b.channels.insert(
                id,
                Channel {
                    service: *service,
                    name: name.clone(),
                    author: a,
                    member_minor: *member_minor,
                    patron_minor: *patron_minor,
                    issues: BTreeMap::new(),
                    latest: BTreeMap::new(),
                    payments: BTreeMap::new(),
                },
            );
            return;
        }
        let c = b.channels.get_mut(&r.channel.unwrap()).unwrap();
        match &r.action {
            Open { .. } => unreachable!(),
            Promise {
                title,
                tier,
                due_minute,
            } => {
                c.issues.insert(
                    id,
                    Issue {
                        title: title.clone(),
                        tier: *tier,
                        due: *due_minute,
                        published: None,
                        withdrawn: false,
                    },
                );
            }
            Publish {
                issue,
                body,
                document,
            } => {
                let tier = c.issues[issue].tier;
                let addressed = if c.service == Service::Substack {
                    c.latest
                        .keys()
                        .copied()
                        .filter(|&r| {
                            w.residents.get(&r).is_some_and(|p| eligible(p, t))
                                && c.active(r, t.0).is_some_and(|m| m.tier >= tier)
                        })
                        .collect()
                } else {
                    BTreeSet::new()
                };
                c.issues.get_mut(issue).unwrap().published = Some(Release {
                    seq: id,
                    minute: t.0,
                    body: body.clone(),
                    document: document.clone(),
                    addressed,
                });
            }
            Withdraw { issue } => c.issues.get_mut(issue).unwrap().withdrawn = true,
            Join { .. } | Renew { .. } => {
                let tier = match r.action {
                    Join { tier } => tier,
                    Renew { .. } => c.latest(a).unwrap().1.next.unwrap(),
                    _ => unreachable!(),
                };
                c.payments.insert(
                    id,
                    Payment {
                        reader: a,
                        total: r.quote_minor,
                        refunded: None,
                        period: Some(Period {
                            tier,
                            until: t.0 + PERIOD,
                            next: Some(tier),
                            promised: self.promise.into_iter().collect(),
                        }),
                    },
                );
                c.latest.insert(a, id);
            }
            Upgrade { period, tier } => {
                let p = c.payments.get_mut(period).unwrap();
                p.total += r.quote_minor;
                let m = p.period.as_mut().unwrap();
                m.tier = *tier;
                m.next = Some(*tier);
                m.promised.extend(self.promise);
            }
            Next { period, tier } => {
                c.payments
                    .get_mut(period)
                    .unwrap()
                    .period
                    .as_mut()
                    .unwrap()
                    .next = Some(*tier)
            }
            Cancel { period } => {
                c.payments
                    .get_mut(period)
                    .unwrap()
                    .period
                    .as_mut()
                    .unwrap()
                    .next = None
            }
            Tip { .. } => {
                c.payments.insert(
                    id,
                    Payment {
                        reader: a,
                        total: r.quote_minor,
                        refunded: None,
                        period: None,
                    },
                );
            }
            Refund { payment } => c.payments.get_mut(payment).unwrap().refunded = Some(id),
        }
    }
}
