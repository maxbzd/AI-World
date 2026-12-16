//! Opt-in coordinator. Compiled with #87 and #142 by the integration recipe.
//! One ad event and its required R6 payments form a single SQLite transaction.
//! No ad balance, second scheduler or parallel event store.
use super::{Contract, Grant, MAX, NOTICE, remaining_estimate};
use crate::{
    events::Event,
    life,
    payments::{Account, Basis, Command as Bill, Operation, Terms},
    social::reading::attention::{self, Choice, Memory, Slot},
    time::SimTime,
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, VecDeque};

mod commit;
pub(crate) use commit::verify;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Book(Contract),
    Read {
        campaign: i64,
        week: SimTime,
        start: SimTime,
        minutes: i64,
    },
    Apply {
        campaign: i64,
        impression: i64,
    },
    Buy {
        campaign: i64,
        application: i64,
        price_minor: i64,
    },
    Close {
        campaign: i64,
    },
}
impl Action {
    fn campaign(&self, seq: i64) -> i64 {
        match self {
            Self::Book(_) => seq,
            Self::Read { campaign, .. }
            | Self::Apply { campaign, .. }
            | Self::Buy { campaign, .. }
            | Self::Close { campaign } => *campaign,
        }
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world_id: String,
    pub request_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub action: Action,
}

/// A choice from #87 bound to the visible label, slot and active world.
/// The fields cannot be synthesized or changed by an API consumer. An
/// unmarked read is still useful to the reader but cannot be invoiced.
pub struct Observation {
    world_id: String,
    campaign: Option<i64>,
    slot: Slot,
    choice: Choice,
}
impl Observation {
    pub fn choice(&self) -> &Choice {
        &self.choice
    }
}
pub fn observe(
    w: &World,
    active_world: &str,
    placement: Option<(i64, &Grant<'_>)>,
    slot: Slot,
    memory: &mut Memory,
    grant: impl Fn(&crate::world::PostRec, SimTime) -> Option<attention::Grant>,
) -> Option<Observation> {
    if slot.start != w.now {
        return None;
    }
    let campaign = placement
        .and_then(|(id, g)| w.advertising.card(w, active_world, id, slot.reader, g))
        .map(|c| c.campaign);
    let choice = attention::choose(w, slot, memory, grant)?;
    Some(Observation {
        world_id: active_world.to_owned(),
        campaign,
        slot,
        choice,
    })
}

/// Trusted, ephemeral host data. Never deserialize this from a wire request.
/// The host asserts the exact terms (including current public authorization,
/// availability, reader's intent or the company's capture/cancel authority).
pub struct Admission<'a> {
    pub active_world: &'a str,
    pub actor: u32,
    pub confirmed: &'a Command,
    pub available: bool,
    pub allowed: bool,
    pub grant: Option<Grant<'a>>,
    /// Current, private #87 result for this session. Offered/unopened is not a read.
    pub observation: Option<&'a Observation>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    payload_version: u16,
    command: Command,
    label: String,
    source_seq: Option<i64>,
    /// Derived, not accepted from the caller. Must be followed by exactly
    /// these #142 records in this order. No other event may intervene.
    payments: Vec<Bill>,
}

#[derive(Clone, Debug, Serialize, Default)]
struct Reader {
    impression: i64,
    application: Option<i64>,
    purchase: Option<i64>,
}
#[derive(Clone, Debug, Serialize)]
struct Campaign {
    deal: Contract,
    owner: u32,
    start: SimTime,
    slots: i64,
    closed: bool,
    readers: BTreeMap<u32, Reader>,
}
#[derive(Clone, Debug, Serialize, Default)]
pub struct State {
    campaigns: BTreeMap<i64, Campaign>,
    requests: BTreeMap<String, (i64, u64)>,
    last_read: BTreeMap<u32, SimTime>,
    offsets: BTreeMap<u32, (SimTime, i64)>,
    pending: VecDeque<Bill>,
    seal: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Reply {
    pub accepted: bool,
    pub reason: String,
    pub revision: i64,
    pub event_refs: Vec<i64>,
    /// Reading was already budgeted once by #87. No extra time for settlement.
    pub cost_minutes: i64,
    pub read_minutes: i64,
    pub sponsor_delta_minor: i64,
    pub reader_delta_minor: i64,
    pub author_delta_minor: i64,
}

/// No reader list or inferred audience.
#[derive(Debug, Serialize)]
pub struct Summary {
    pub impressions: usize,
    pub applications: usize,
    pub purchases: usize,
    pub spent_minor: i64,
    pub to_release_minor: i64,
    pub returned_minor: i64,
    pub closed: bool,
}
#[derive(Debug, Serialize)]
pub struct Card<'a> {
    pub label: &'static str,
    pub campaign: i64,
    pub sponsor: u32,
    pub author: u32,
    pub topic: &'a str,
    pub app_id: i64,
    pub account_id: i64,
    pub post_id: u32,
    pub pass_minor: i64,
}

type Decision<T> = Result<T, &'static str>;
macro_rules! require {
    ($cond:expr,$why:literal) => {
        if !($cond) {
            return Err($why);
        }
    };
}

fn adult(w: &World, id: u32, t: SimTime) -> bool {
    w.residents
        .get(&id)
        .is_some_and(|r| r.alive && !r.real && r.age(t) >= 18)
}
fn eligible(w: &World, c: &Contract, t: SimTime) -> bool {
    let o = &c.offer;
    c.quote(&o.world_id, t).is_some()
        && adult(w, o.author, t)
        && w.posts.iter().any(|p| {
            p.id == o.post_id && p.author == o.author && p.at == o.created && p.topic == o.topic
        })
        && w.businesses
            .get(&o.service)
            .is_some_and(|b| b.open && adult(w, b.owner, t))
}
fn seller(w: &World, deal: &Contract, owner: u32, t: SimTime) -> bool {
    adult(w, owner, t)
        && w.businesses
            .get(&deal.company)
            .is_some_and(|b| b.open && b.owner == owner)
}

impl State {
    pub(crate) fn digest(&self, original: u64) -> u64 {
        if self.requests.is_empty() {
            original
        } else {
            crate::rng::mix(original, self.seal)
        }
    }
    pub(crate) fn monthly(&self, t: SimTime, author: u32, estimate: i64) -> i64 {
        let paid = self
            .offsets
            .get(&author)
            .filter(|x| x.0 == t)
            .map_or(0, |x| x.1);
        remaining_estimate(estimate, paid)
    }
    /// Read-only summary for the current owner in the active session.
    pub fn summary(&self, w: &World, world: &str, owner: u32, id: i64) -> Option<Summary> {
        let c = self.campaigns.get(&id)?;
        if !std::ptr::eq(self, &w.advertising)
            || c.owner != owner
            || c.deal.offer.world_id != world
            || !seller(w, &c.deal, owner, w.now)
        {
            return None;
        }
        let n = c.readers.len();
        let spare = (c.slots - n as i64) * c.deal.offer.rate_minor;
        Some(Summary {
            impressions: n,
            applications: c
                .readers
                .values()
                .filter(|r| r.application.is_some())
                .count(),
            purchases: c.readers.values().filter(|r| r.purchase.is_some()).count(),
            spent_minor: n as i64 * c.deal.offer.rate_minor,
            to_release_minor: if c.closed { 0 } else { spare },
            returned_minor: if c.closed { spare } else { 0 },
            closed: c.closed,
        })
    }
    /// The actor and current grant are resolved afresh by the host. A preview
    /// cannot acknowledge a read. Revocation removes the label and all terms.
    pub fn card(
        &self,
        w: &World,
        world: &str,
        id: i64,
        viewer: u32,
        grant: &Grant<'_>,
    ) -> Option<Card<'_>> {
        let c = self.campaigns.get(&id)?;
        let o = &c.deal.offer;
        if !std::ptr::eq(self, &w.advertising)
            || c.closed
            || !grant.permits(world, w.now)
            || grant.offer != o
            || !eligible(w, &c.deal, w.now)
            || !seller(w, &c.deal, c.owner, w.now)
            || !adult(w, viewer, w.now)
            || [c.owner, o.author].contains(&viewer)
            || c.readers.len() as i64 >= c.slots
            || c.readers.contains_key(&viewer)
        {
            return None;
        }
        Some(Card {
            label: NOTICE,
            campaign: id,
            sponsor: c.deal.company,
            author: o.author,
            topic: &o.topic,
            app_id: o.app_id,
            account_id: o.account_id,
            post_id: o.post_id,
            pass_minor: c.deal.pass_minor,
        })
    }
    /// Confirmed personal pass receipt, not proof of delivery or use.
    pub fn pass_receipt(&self, world: &str, viewer: u32, id: i64) -> Option<i64> {
        let c = self.campaigns.get(&id)?;
        if c.deal.offer.world_id != world {
            return None;
        }
        c.readers.get(&viewer)?.purchase
    }
    fn take(&mut self, record: &Record, at: SimTime) {
        use Action::*;
        let cmd = &record.command;
        let seq = cmd.expected_revision + 1;
        let key = cmd.action.campaign(seq);
        let fingerprint = crate::rng::fnv1a(&serde_json::to_vec(record).expect("ad data"));
        self.requests.insert(cmd.key(), (seq, fingerprint));
        self.seal = crate::rng::mix(self.seal, fingerprint);
        self.pending.extend(record.payments.iter().cloned());
        if let Book(deal) = &cmd.action {
            self.campaigns.insert(
                seq,
                Campaign {
                    deal: deal.clone(),
                    owner: cmd.actor,
                    start: at,
                    slots: record.payments.len() as i64,
                    closed: false,
                    readers: BTreeMap::new(),
                },
            );
            return;
        }
        let c = self.campaigns.get_mut(&key).expect("validated campaign");
        match cmd.action {
            Read { week, .. } => {
                self.last_read.insert(cmd.actor, week);
                c.readers.insert(
                    cmd.actor,
                    Reader {
                        impression: seq,
                        ..Reader::default()
                    },
                );
            }
            Apply { .. } => c.readers.get_mut(&cmd.actor).unwrap().application = Some(seq),
            Buy { .. } => c.readers.get_mut(&cmd.actor).unwrap().purchase = Some(seq + 1),
            Close { .. } => c.closed = true,
            Book(_) => unreachable!(),
        }
    }
}

/// Called by World::apply only after replay or live staging validation.
pub(crate) fn apply(w: &mut World, t: SimTime, ev: &Event) {
    match ev {
        Event::Advertising { record } => w.advertising.take(record, t),
        Event::Payment { record } if !w.advertising.pending.is_empty() => {
            w.advertising.pending.pop_front();
            if let (Operation::Capture { .. }, Account::Resident(id)) =
                (record.command.kind, record.command.terms.recipient)
            {
                let due = t.next_monthly(1, 0);
                let already = w
                    .advertising
                    .offsets
                    .get(&id)
                    .filter(|x| x.0 == due)
                    .map_or(0, |x| x.1);
                let amount = record.movement.recipient;
                w.advertising.offsets.insert(id, (due, already + amount));
                w.residents.get_mut(&id).unwrap().life.earned_creator += amount;
            }
        }
        _ => {}
    }
}

impl Command {
    fn key(&self) -> String {
        format!("{}:{}", self.world_id, self.request_id)
    }
    fn access(&self, host: &Admission<'_>, w: &World) -> Decision<()> {
        require!(
            host.active_world == self.world_id && host.actor == self.actor,
            "scope"
        );
        require!(host.allowed && host.confirmed == self, "denied");
        require!(host.available, "busy");
        if matches!(self.action, Action::Close { .. }) {
            return Ok(());
        }
        let deal = match &self.action {
            Action::Book(c) => c,
            other => {
                &w.advertising
                    .campaigns
                    .get(&other.campaign(0))
                    .ok_or("missing")?
                    .deal
            }
        };
        let g = host.grant.as_ref().ok_or("private")?;
        require!(
            g.permits(&self.world_id, w.now) && g.offer == &deal.offer,
            "revoked"
        );
        if let Action::Read {
            week,
            start,
            minutes,
            ..
        } = self.action
        {
            let seen = host.observation.ok_or("no_read")?;
            require!(
                seen.world_id == self.world_id && seen.campaign == Some(self.action.campaign(0)),
                "missing_label"
            );
            let slot = seen.slot;
            let choice = &seen.choice;
            let r = choice.read.as_ref().ok_or("no_read")?;
            require!(
                slot.reader == self.actor
                    && slot.week == week
                    && slot.start == start
                    && choice.opened
                    && choice.offered.contains(&r.post_id)
                    && r.post_id == g.offer.post_id
                    && r.app_id == g.offer.app_id as u64
                    && r.account_id == g.offer.account_id as u64
                    && r.cost_minutes == minutes
                    && minutes <= choice.budget
                    && choice.budget <= 8,
                "wrong_read"
            );
        }
        Ok(())
    }
    fn plan(&self, w: &World, seq: i64, at: SimTime) -> Decision<Record> {
        use Action::*;
        require!(
            (1..=MAX - 8).contains(&seq)
                && self.expected_revision == seq - 1
                && w.journal_revision == seq - 1
                && self.expected_minute == at.0
                && at >= w.start
                && at <= SimTime::from_ymd(9999, 12, 31),
            "stale"
        );
        require!(
            !self.request_id.is_empty()
                && self.request_id.len() <= 72
                && self
                    .request_id
                    .bytes()
                    .all(|v| v.is_ascii_alphanumeric() || b"-_.".contains(&v)),
            "bad_key"
        );
        let state = &w.advertising;
        require!(!state.requests.contains_key(&self.key()), "conflict");
        let id = self.action.campaign(seq);
        let actor = self.actor;
        let mut charges = Vec::new();
        let mut source = None;
        let mut slot = |deal: &Contract, owner: u32, tx: i64, op: Operation| {
            charges.push((
                owner,
                op,
                "ad_slot",
                tx,
                Account::Business(deal.company),
                Account::Resident(deal.offer.author),
                deal.offer.service,
                deal.offer.rate_minor,
            ));
        };
        if let Book(c) = &self.action {
            let q = c.quote(&self.world_id, at).ok_or("terms")?;
            require!(
                eligible(w, c, at) && seller(w, c, actor, at) && c.offer.author != actor,
                "ineligible"
            );
            require!(life::available(&w.residents[&actor], at), "busy");
            require!(w.businesses[&c.company].cash_minor >= q.hold_minor, "funds");
            require!(
                !state.campaigns.values().any(|a| !a.closed
                    && a.deal.offer.world_id == self.world_id
                    && (a.deal.offer.post_id == c.offer.post_id || a.deal.company == c.company)),
                "already_booked"
            );
            for n in 1..=q.slots {
                slot(c, actor, id + n, Operation::Hold);
            }
        } else {
            let c = state.campaigns.get(&id).ok_or("missing")?;
            let d = &c.deal;
            require!(
                !c.closed && d.offer.world_id == self.world_id && at >= c.start,
                "closed_or_foreign"
            );
            require!(seller(w, d, c.owner, at), "seller");
            let index = c.readers.len() as i64;
            if let Close { .. } = self.action {
                require!(actor == c.owner, "denied");
                source = Some(id);
                for n in index + 1..=c.slots {
                    slot(
                        d,
                        c.owner,
                        id + n,
                        Operation::Cancel {
                            transaction_id: id + n,
                        },
                    );
                }
            } else {
                require!(
                    eligible(w, d, at)
                        && adult(w, actor, at)
                        && life::available(&w.residents[&actor], at)
                        && ![c.owner, d.offer.author].contains(&actor),
                    "ineligible"
                );
                match self.action {
                    Read {
                        week,
                        start,
                        minutes,
                        ..
                    } => {
                        require!(
                            (1..=8).contains(&minutes)
                                && week >= w.start
                                && week <= start
                                && start >= c.start
                                && start <= at
                                && start.0 < week.0 + 1440
                                && start.0 + minutes == at.0
                                && d.offer.created <= week
                                && w.paths.get(&actor).and_then(|p| p.last_week) == Some(week),
                            "time"
                        );
                        require!(
                            state
                                .last_read
                                .get(&actor)
                                .is_none_or(|last| last.plus_days(7) <= week)
                                && !c.readers.contains_key(&actor)
                                && index < c.slots,
                            "exhausted"
                        );
                        let author = &w.residents[&d.offer.author];
                        require!(
                            author
                                .life
                                .earned_creator
                                .checked_add(d.offer.rate_minor)
                                .is_some(),
                            "overflow"
                        );
                        source = Some(id);
                        let tx = id + index + 1;
                        slot(d, c.owner, tx, Operation::Capture { transaction_id: tx });
                    }
                    Apply { impression, .. } => {
                        let r = c.readers.get(&actor).ok_or("no_read")?;
                        require!(
                            impression == r.impression && r.application.is_none(),
                            "wrong_source"
                        );
                        source = Some(impression);
                    }
                    Buy {
                        application,
                        price_minor,
                        ..
                    } => {
                        let r = c.readers.get(&actor).ok_or("no_read")?;
                        require!(
                            r.application == Some(application)
                                && r.purchase.is_none()
                                && price_minor == d.pass_minor,
                            "wrong_order"
                        );
                        source = Some(application);
                        charges.push((
                            actor,
                            Operation::Pay,
                            "ad_pass",
                            application,
                            Account::Resident(actor),
                            Account::Business(d.company),
                            d.offer.service,
                            d.pass_minor,
                        ));
                    }
                    _ => unreachable!(),
                }
            }
        }
        let payments = charges
            .into_iter()
            .enumerate()
            .map(
                |(i, (actor, kind, basis, number, payer, recipient, service, amount_minor))| Bill {
                    world_id: self.world_id.clone(),
                    request_id: format!("ad152:{seq}:{i}"),
                    actor,
                    expected_revision: seq + i as i64,
                    expected_minute: at.0,
                    kind,
                    terms: Terms {
                        payer,
                        recipient,
                        service,
                        currency: "UAH".into(),
                        amount_minor,
                        fee_minor: 0,
                        basis_ref: Basis {
                            world_id: self.world_id.clone(),
                            kind: basis.into(),
                            id: number,
                            version: 1,
                        },
                    },
                },
            )
            .collect();
        Ok(Record {
            payload_version: 1,
            command: self.clone(),
            label: NOTICE.into(),
            source_seq: source,
            payments,
        })
    }
}

pub(crate) fn reserved(bill: &Bill) -> bool {
    matches!(bill.terms.basis_ref.kind.as_str(), "ad_slot" | "ad_pass")
        || bill.request_id.starts_with("ad152:")
}
pub(crate) fn check(w: &World, seq: i64, at: SimTime, ev: &Event) -> anyhow::Result<()> {
    if let Some(cmd) = w.advertising.pending.front() {
        crate::payments::check(w, seq, at, ev)?;
        anyhow::ensure!(
            matches!(ev,Event::Payment{record} if &record.command==cmd),
            "Нарушена связь рекламной операции и оплаты №{seq}"
        );
    } else if let Event::Advertising { record } = ev {
        anyhow::ensure!(
            record.command.plan(w, seq, at).ok().as_ref() == Some(record.as_ref()),
            "Повреждён рекламный договор №{seq}"
        );
    } else if let Event::Payment { record } = ev {
        anyhow::ensure!(
            !reserved(&record.command),
            "Оплата рекламы без основания №{seq}"
        );
    }
    Ok(())
}
