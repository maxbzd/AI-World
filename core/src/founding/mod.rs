//! Optional agreements for fictional products. Shares are contractual revenue weights,
//! not corporate stock. A worker's job, wage and employer never imply consent.
use crate::{
    events::Event,
    model::{Delta, Stat},
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap as Map, BTreeSet as Set};
mod allocation;
mod journal;
pub use journal::{Request, call};
pub(crate) use journal::{scheduled_turn, validate_if_used};

type Id = i64;
type Who = u32;
const WHOLE: u16 = 10_000;
pub(crate) const CAUSE: &str = "founding_agreement_150_v1";
const PROTOTYPE_MIN: i64 = 90;
const LABOR_COST: i64 = 75;
/// Skill is on R6's 0..100 scale. Threshold 30 is an explicit illustrative
/// basic skill requirement, not a fitted prevalence estimate. Traits are 0..1.
fn wants_start(skill: f32, openness: f32, diligence: f32, cash: i64) -> bool {
    skill >= 30.0 && openness > 0.63 && diligence > 0.54 && cash >= 3 * LABOR_COST
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Form {
    Solo,
    Cooperative,
    Company,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Duty {
    Design,
    Build,
    Check,
}
/// Closed vocabulary; player input is not retained, sent or executed.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Count,
    Distinct,
}
impl Service {
    fn use_it(self, data: &[i32]) -> usize {
        match self {
            Self::Count => data.len(),
            Self::Distinct => data.iter().collect::<Set<_>>().len(),
        }
    }
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    /// A standing preference distinct from declining a particular invitation.
    Career {
        allow_founding: bool,
    },
    Start {
        title: String,
        form: Form,
        service: Service,
        price_minor: i64,
        company: Option<u32>,
    },
    Invite {
        resident: Who,
        bps: u16,
        duty: Duty,
    },
    Accept,
    Decline,
    Work,
    Ready,
    Buy,
    Nominate {
        resident: Who,
    },
    TakeLead,
    Leave,
    Close,
    /// An immutable statement of authorship, not a grant on someone else's product.
    Cite {
        source_seq: i64,
    },
}
impl Op {
    fn minutes(&self) -> i64 {
        match self {
            Self::Career { .. } => 0,
            Self::Start { .. } => 15,
            Self::Work => 30,
            Self::Ready => 10,
            _ => 2,
        }
    }
}
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
struct Terms {
    bps: u16,
    duty: Duty,
}
#[derive(Clone, Debug, Serialize)]
struct Agreement {
    founder: Who,
    lead: Who,
    title: String,
    city: String,
    form: Form,
    company: Option<u32>,
    service: Service,
    price_minor: i64,
    members: Map<Who, Terms>,
    offers: Map<Who, Terms>,
    refused: Set<Who>,
    nominee: Option<Who>,
    labor: Map<Who, i64>,
    materials_minor: Map<Who, i64>,
    paid_minor: Map<Who, i64>,
    licensed: Set<Who>,
    sources: Set<i64>,
    ready: bool,
    closed: bool,
}
#[derive(Clone, Default)]
struct Ledger {
    employee_only: Set<Who>,
    products: Map<Id, Agreement>,
    reserved: Map<(i64, Who), i64>,
    origins: Map<i64, (Who, &'static str)>,
}

fn valid(w: &World, actor: Who, t: SimTime) -> Result<&Resident> {
    let r = w.residents.get(&actor).context("resident unavailable")?;
    ensure!(
        r.alive
            && !r.real
            && !r.deployed
            && r.away.is_none()
            && r.age(t) >= 18
            && r.jail_until.is_none_or(|until| until <= t),
        "resident unavailable"
    );
    Ok(r)
}
fn checked_cash(w: &World, who: Who, delta: i64, fx: &mut Vec<(Who, Delta)>) -> Result<()> {
    let after = w.residents[&who]
        .cash_minor
        .checked_add(delta)
        .context("cash overflow")?;
    ensure!(delta >= 0 || after >= 0, "insufficient money");
    if delta != 0 {
        fx.push((who, Delta::Cash { amount: delta }));
    }
    Ok(())
}
/// Integer-only conservation. A tiny remainder goes to the current steward under
/// the agreement; it does not vanish or go to a former partner.
fn payout(m: &Map<Who, Terms>, lead: Who, price: i64) -> Result<Map<Who, i64>> {
    allocation::distribute(m.iter().map(|(&id, t)| (id, t.bps)), lead, price)
        .context("invalid shares")
}
impl Ledger {
    fn reserve(&mut self, at: SimTime, actor: Who, n: i64) {
        let v = self
            .reserved
            .entry((at.0.div_euclid(1440), actor))
            .or_default();
        *v = v.saturating_add(n.max(0));
    }
    fn transition(
        &mut self,
        w: &World,
        at: SimTime,
        seq: i64,
        actor: Who,
        id: Id,
        op: &Op,
    ) -> Result<Event> {
        let r = valid(w, actor, at)?;
        let mins = op.minutes();
        if let Op::Career { allow_founding } = op {
            ensure!(id == 0, "career targets self");
            if *allow_founding {
                ensure!(
                    self.employee_only.remove(&actor),
                    "unchanged career preference"
                );
            } else {
                ensure!(
                    self.employee_only.insert(actor),
                    "unchanged career preference"
                );
                for p in self.products.values_mut() {
                    p.offers.remove(&actor);
                    if p.nominee == Some(actor) {
                        p.nominee = None;
                    }
                }
            }
            return Ok(Event::Effects {
                id: actor,
                cause: CAUSE.into(),
                effects: vec![],
            });
        }
        if self.employee_only.contains(&actor)
            && matches!(op, Op::Start { .. } | Op::Accept | Op::TakeLead)
        {
            bail!("employee-only preference");
        }

        let job = r.occupation.as_ref().map_or_else(
            || {
                if at.weekday() < 5 && r.profession.is_some() {
                    480
                } else {
                    0
                }
            },
            |o| o.schedule.minutes(at),
        );
        let study = if at.weekday() < 5 && r.studying.is_some() {
            150
        } else {
            0
        };
        ensure!(
            self.reserved
                .get(&(at.0.div_euclid(1440), actor))
                .copied()
                .unwrap_or(0)
                .saturating_add(mins)
                <= 960 - job - study,
            "no free minutes"
        );
        ensure!(
            r.body.energy >= 15.0 + mins as f32 / 10.0,
            "insufficient energy"
        );
        ensure!(
            !w.paths
                .get(&actor)
                .and_then(|p| p.booking.as_ref())
                .is_some_and(|b| b.when.0 < at.0 + mins && at.0 < b.when.0 + 90),
            "meeting conflicts"
        );
        let mut fx = vec![(
            actor,
            Delta::Stat {
                stat: Stat::Energy,
                d: -(mins as f32) / 10.0,
            },
        )];
        if let Op::Start {
            title,
            form,
            service,
            price_minor,
            company,
        } = op
        {
            ensure!(
                id == 0
                    && (1..=1_000_000).contains(price_minor)
                    && !title.is_empty()
                    && title == title.trim()
                    && title.chars().count() <= 64
                    && !title.chars().any(char::is_control),
                "invalid terms"
            );
            if *form == Form::Company {
                let firm = company
                    .and_then(|id| w.businesses.get(&id))
                    .context("choose an existing studio")?;
                ensure!(
                    firm.open && firm.owner == actor && firm.city == r.city,
                    "studio unavailable"
                );
            } else {
                ensure!(company.is_none(), "only a company can sign as studio");
            }
            let company = *company;
            self.products.insert(
                seq,
                Agreement {
                    founder: actor,
                    lead: actor,
                    title: title.clone(),
                    city: r.city.clone(),
                    form: *form,
                    company,
                    service: *service,
                    price_minor: *price_minor,
                    members: Map::from([(
                        actor,
                        Terms {
                            bps: WHOLE,
                            duty: Duty::Design,
                        },
                    )]),
                    offers: Map::new(),
                    refused: Set::new(),
                    nominee: None,
                    labor: Map::new(),
                    materials_minor: Map::new(),
                    paid_minor: Map::new(),
                    licensed: Set::new(),
                    sources: Set::new(),
                    ready: false,
                    closed: false,
                },
            );
        } else {
            let p = self.products.get_mut(&id).context("product unavailable")?;
            let administrative = matches!(
                op,
                Op::Leave | Op::Nominate { .. } | Op::TakeLead | Op::Close | Op::Decline
            );
            ensure!(
                !p.closed && (r.city == p.city || administrative),
                "product unavailable"
            );
            let owner = p.lead == actor;
            let member = p.members.contains_key(&actor);
            if !member {
                let invited =
                    p.offers.contains_key(&actor) && matches!(op, Op::Accept | Op::Decline);
                let public_purchase = p.ready && matches!(op, Op::Buy);
                ensure!(invited || public_purchase, "product unavailable");
            }
            if p.company
                .is_some_and(|n| !w.businesses.get(&n).is_some_and(|b| b.open))
            {
                ensure!(
                    matches!(
                        op,
                        Op::Close | Op::Leave | Op::Nominate { .. } | Op::TakeLead | Op::Decline
                    ),
                    "studio is closed"
                );
            }
            match op {
                Op::Start { .. } | Op::Career { .. } => unreachable!(),
                Op::Invite {
                    resident,
                    bps,
                    duty,
                } => {
                    ensure!(
                        owner && p.form != Form::Solo && *bps > 0 && !p.ready,
                        "invitation unavailable"
                    );
                    let partner = valid(w, *resident, at)?;
                    ensure!(
                        partner.city == p.city
                            && !self.employee_only.contains(resident)
                            && !p.members.contains_key(resident)
                            && !p.offers.contains_key(resident)
                            && !p.refused.contains(resident),
                        "invitation unavailable"
                    );
                    let pending: u32 = p.offers.values().map(|t| u32::from(t.bps)).sum();
                    ensure!(
                        pending + u32::from(*bps) < u32::from(p.members[&actor].bps),
                        "insufficient unpromised share"
                    );
                    p.offers.insert(
                        *resident,
                        Terms {
                            bps: *bps,
                            duty: *duty,
                        },
                    );
                }
                Op::Accept => {
                    let terms = p.offers.remove(&actor).context("invitation unavailable")?;
                    ensure!(!p.ready, "invitation expired");
                    let lead = p.members.get_mut(&p.lead).unwrap();
                    lead.bps = lead
                        .bps
                        .checked_sub(terms.bps)
                        .context("no available share")?;
                    p.members.insert(actor, terms);
                }
                Op::Decline => {
                    ensure!(p.offers.remove(&actor).is_some(), "invitation unavailable");
                    p.refused.insert(actor);
                }
                Op::Work => {
                    ensure!(member && !p.ready, "work unavailable");
                    checked_cash(w, actor, -LABOR_COST, &mut fx)?;
                    *p.labor.entry(actor).or_default() += mins;
                    *p.materials_minor.entry(actor).or_default() += LABOR_COST;
                }
                Op::Ready => {
                    ensure!(
                        owner && !p.ready && (p.form != Form::Cooperative || p.members.len() >= 2),
                        "prototype unavailable"
                    );
                    ensure!(
                        p.labor.values().sum::<i64>() >= PROTOTYPE_MIN
                            && p.members
                                .keys()
                                .all(|id| p.labor.get(id).copied().unwrap_or(0) >= 30),
                        "prototype needs actual contributions"
                    );
                    p.ready = true;
                    p.offers.clear();
                }
                Op::Buy => {
                    ensure!(
                        p.ready && !member && !p.licensed.contains(&actor),
                        "purchase unavailable"
                    );
                    let parts = payout(&p.members, p.lead, p.price_minor)?;
                    for (&who, &delta) in &parts {
                        let payee = w.residents.get(&who).context("payee unavailable")?;
                        ensure!(payee.alive && payee.city == p.city, "payee unavailable");
                        checked_cash(w, who, delta, &mut fx)?;
                    }
                    checked_cash(w, actor, -p.price_minor, &mut fx)?;
                    for (who, n) in parts {
                        let v = p.paid_minor.entry(who).or_default();
                        *v = v.checked_add(n).context("cumulative payout overflow")?;
                    }
                    p.licensed.insert(actor);
                }
                Op::Nominate { resident } => {
                    ensure!(
                        owner && *resident != actor && p.members.contains_key(resident),
                        "handover unavailable"
                    );
                    valid(w, *resident, at)?;
                    p.nominee = Some(*resident);
                }
                Op::TakeLead => {
                    ensure!(member && p.nominee == Some(actor), "handover unavailable");
                    p.lead = actor;
                    p.nominee = None;
                    p.offers.clear();
                }
                Op::Leave => {
                    ensure!(member && !owner, "handover or close first");
                    let old = p.members.remove(&actor).unwrap();
                    p.members.get_mut(&p.lead).unwrap().bps += old.bps;
                    if p.nominee == Some(actor) {
                        p.nominee = None;
                    }
                }
                Op::Close => {
                    ensure!(owner, "close unavailable");
                    p.closed = true;
                    p.offers.clear();
                    p.nominee = None;
                }
                Op::Cite { source_seq } => {
                    ensure!(
                        owner
                            && self
                                .origins
                                .get(source_seq)
                                .is_some_and(|(who, _)| *who == actor)
                            && p.sources.insert(*source_seq),
                        "author source unavailable"
                    );
                }
            }
        }
        self.reserve(at, actor, mins);
        Ok(Event::Effects {
            id: actor,
            cause: CAUSE.into(),
            effects: fx,
        })
    }
    fn view(&self, w: &World, actor: Who) -> Result<Value> {
        let r = valid(w, actor, w.now)?;
        let mut agreements = vec![];
        let mut offers = vec![];
        let mut catalog = vec![];
        for (&id, p) in &self.products {
            if p.members.contains_key(&actor) {
                agreements.push(json!({"id":id,"title":p.title,"form":p.form,"company":p.company,"founder":p.founder,"lead":p.lead,"members":p.members,"nominee":p.nominee,"work_minutes":p.labor,"materials_minor":p.materials_minor,"paid_minor":p.paid_minor,"sources":p.sources,"ready":p.ready,"closed":p.closed}));
            }
            if let Some(t) = p.offers.get(&actor) {
                offers.push(
                    json!({"id":id,"title":p.title,"terms":t,"form":p.form,"price_minor":p.price_minor,"returns_to_lead_on_exit":true,"prototype_minutes":PROTOTYPE_MIN,"minimum_personal_work_minutes":30,"materials_per_30_minutes_minor":LABOR_COST,"steward_can_close":true,"rounding_remainder":"current_steward"}),
                );
            }
            if p.ready
                && !p.closed
                && p.city == r.city
                && p.company
                    .is_none_or(|n| w.businesses.get(&n).is_some_and(|b| b.open))
            {
                catalog.push(json!({"id":id,"title":p.title,"service":p.service,"price_minor":p.price_minor,"licensed":p.licensed.contains(&actor)}));
            }
        }
        Ok(
            json!({"agreements":agreements,"offers":offers,"catalog":catalog,"cash_minor":r.cash_minor,"city":r.city,"skill":r.skill,"allow_founding":!self.employee_only.contains(&actor),"profession":r.profession,"employer":r.employer,
   "owned_companies":w.businesses.values().filter(|b|b.owner==actor && b.open && b.city==r.city).map(|b|b.id).collect::<Vec<_>>(),"companies_founded":r.life.businesses_founded,"reserved_today":self.reserved.get(&(w.now.0.div_euclid(1440),actor)).unwrap_or(&0)}),
        )
    }
    fn execute(&self, w: &World, actor: Who, id: Id, data: &[i32]) -> Result<Value> {
        let r = valid(w, actor, w.now)?;
        let p = self.products.get(&id).context("service unavailable")?;
        ensure!(
            p.ready
                && !p.closed
                && r.city == p.city
                && p.company
                    .is_none_or(|n| w.businesses.get(&n).is_some_and(|b| b.open))
                && (p.members.contains_key(&actor) || p.licensed.contains(&actor))
                && data.len() <= 512,
            "service unavailable"
        );
        Ok(json!({"result":p.service.use_it(data),"service":p.service}))
    }
}

#[cfg(test)]
mod tests;
