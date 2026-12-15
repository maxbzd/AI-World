//! Typed, append-only evidence. Rebuild progress from actual R6 records;
//! never trust narrative, a proposed plan, or `ok` in isolation.
use crate::{
    engine::{CONTACTS, MARK, WEEKS, slot},
    goal::{FEE, Goal},
};
use aiworld_core::{
    events::Event,
    initiatives::{Action, Record, Stage},
    life::{Booking, Change},
    model::{Delta, Primitive as P, ResolvedAction as A, Stat, Tier, WakeReason},
    projects::Status,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, ensure};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Serialize, Default, PartialEq)]
pub struct Draft {
    pub id: u32,
    pub peer: u32,
    pub consent: bool,
    pub owner: bool,
    pub guest: bool,
}
#[derive(Debug, Serialize, Default, PartialEq)]
pub struct Ledger {
    pub proof: BTreeMap<String, usize>,
    pub links: Vec<(usize, i64, u32, String)>,
    pub refused: BTreeSet<u32>,
    pub stopped_by: Option<u32>,
    pub attempted: BTreeSet<u32>,
    pub missed: BTreeSet<u32>,
    pub met: BTreeSet<u32>,
    pub booking: Option<Booking>,
    pub draft: Option<Draft>,
    pub minutes: i64,
    pub peer_minutes: i64,
    pub paid: i64,
    pub attempts: usize,
    pub other_spend: i64,
    pub fee_count: usize,
    pub buys: usize,
    pub failed_buy: bool,
    pub failed_minutes: i64,
    pub slots: i64,
}
impl Ledger {
    pub fn full(&self, g: &Goal) -> bool {
        g.missing.is_none()
            && !g.needs().is_empty()
            && g.needs().iter().all(|x| self.proof.contains_key(x))
    }
    pub fn has(&self, k: &str) -> bool {
        self.proof.contains_key(k)
    }
    fn mark(&mut self, k: &str, seq: usize) -> Result<()> {
        ensure!(k == "meet" || !self.has(k), "duplicate proof: {k}");
        self.proof.insert(k.into(), seq);
        Ok(())
    }
    pub fn ready(&self, g: &Goal) -> bool {
        g.gear.iter().chain(g.practice.iter()).all(|k| self.has(k))
    }
}
fn cash(a: &A) -> Vec<(u32, i64)> {
    a.effects
        .iter()
        .filter_map(|(id, d)| {
            if let Delta::Cash { amount } = d {
                Some((*id, *amount))
            } else {
                None
            }
        })
        .collect()
}
fn voiced(a: &A, from: u32, to: u32) -> bool {
    a.effects.iter().any(|(id, d)| {
        *id == from && matches!(d,Delta::Message{to:who,text} if *who==to&&!text.is_empty())
    })
}
fn calendar(
    fx: &[(u32, Delta)],
    actor: u32,
    peer: u32,
    book: &Option<Booking>,
    met: bool,
    failed: bool,
) -> bool {
    let found: Vec<_> = fx
        .iter()
        .filter_map(|(id, d)| {
            if *id == actor
                && let Delta::Life { record } = d
                && let Change::Calendar {
                    booking,
                    other,
                    attended,
                    failed,
                    ..
                } = record.as_ref()
            {
                Some((booking, *other, *attended, *failed))
            } else {
                None
            }
        })
        .collect();
    found == [(book, peer, met, failed)]
}
pub type Log = Vec<(SimTime, Event)>;

pub fn read(g: &Goal, log: &Log, w: &World, spend: bool) -> Result<Ledger> {
    let mut e = Ledger::default();
    let mut serial = 0;
    let mut pilot = None;
    for (i, (t, event)) in log.iter().enumerate() {
        let seq = i + 1;
        if let Event::Reflected {
            id: 1,
            reason: WakeReason::Weekly,
            ..
        } = event
        {
            e.slots += 1;
            ensure!(
                *t == slot(w.start, e.slots) && e.slots <= WEEKS,
                "unexpected slot"
            );
        }
        if let Event::Effects {
            id: 1,
            cause,
            effects,
        } = event
            && cause == "Встреча"
            && let Some(b) = e.booking.clone().filter(|b| b.when == *t)
        {
            let ok = calendar(effects, 1, b.guest, &None, true, false);
            ensure!(
                calendar(effects, 1, b.guest, &None, ok, !ok)
                    && calendar(effects, b.guest, 1, &None, ok, !ok),
                "inconsistent attendance"
            );
            e.booking = None;
            e.links.push((
                seq,
                t.0,
                b.guest,
                if ok {
                    "встретились"
                } else {
                    "неявка"
                }
                .into(),
            ));
            if ok {
                e.met.insert(b.guest);
                e.mark("meet", seq)?;
            } else {
                e.missed.insert(b.guest);
            }
        }
        let Event::ActionResolved {
            id,
            intent,
            actions,
        } = event
        else {
            continue;
        };
        let actor = *id;
        let our = intent == MARK;
        if our {
            ensure!(
                i > 0
                    && actor == 1
                    && actions.len() == 1
                    && *t <= w.now
                    && matches!(&log[i-1],(when,Event::Reflected{id:1,reason:WakeReason::Weekly,intents,source:Some(name),..})
                    if when==t&&intents==&[MARK]&&name=="lab55"),
                "not a weekly decision"
            );
            e.attempts += 1;
        }
        for a in actions {
            if a.ok && matches!(a.primitive, P::Collaborate { .. }) {
                serial += 1
            }
            if our {
                e.links.push((seq, t.0, actor, a.note.clone()));
                if !a.ok {
                    ensure!(a.effects.is_empty(), "failed charge");
                    e.failed_buy |= matches!(a.primitive, P::Buy { .. });
                    e.failed_minutes += a.minutes;
                    continue;
                }
                let debit = -a.cash_delta_for(1);
                let outflows = cash(a);
                ensure!(
                    outflows.is_empty()
                        || (spend
                            && matches!(
                                a.primitive,
                                P::Buy { .. }
                                    | P::Transfer { .. }
                                    | P::Initiative {
                                        action: Action::Work { .. }
                                    }
                            )),
                    "unauthorized expense"
                );
                e.paid += debit.max(0);
                e.minutes += a.minutes;
            } else if actor == 1 && a.ok {
                e.other_spend += (-a.cash_delta_for(1)).max(0);
            }
            if !a.ok {
                continue;
            }
            let related = match a.primitive {
                P::ProjectReply { project, .. }
                | P::Contribute { project, .. }
                | P::StopProject { project } => e.draft.as_ref().is_some_and(|d| d.id == project),
                _ => false,
            };
            if !our && !related {
                continue;
            }
            if !our {
                ensure!(
                    e.draft.as_ref().is_some_and(|d| d.peer == actor),
                    "foreign contributor"
                );
                e.links.push((seq, t.0, actor, a.note.clone()));
                e.peer_minutes += a.minutes;
            }
            match &a.primitive {
                P::Leisure { choice: c } if c.activity == "practice" => {
                    let session = a.effects.iter().any(|(who, fx)| {
                        let Delta::Life { record } = fx else {
                            return false;
                        };
                        let Change::Session {
                            entry,
                            skill: Some(_),
                            ..
                        } = record.as_ref()
                        else {
                            return false;
                        };
                        *who == 1
                            && entry.activity == "practice"
                            && entry.subject == c.subject
                            && entry.at == *t
                            && entry.minutes == 90
                    });
                    ensure!(
                        g.practice.contains(&c.subject) && a.minutes == 90 && session,
                        "practice receipt"
                    );
                    e.mark(&c.subject, seq)?;
                }
                P::Buy {
                    category,
                    tier: Tier::Standard,
                    seller: None,
                } => {
                    let price = a.price.as_ref().context("missing quote")?;
                    let items=a.effects.iter().filter(|(who,fx)|{
                        *who==1 && matches!(fx,Delta::GainItem{category:k,tier:Tier::Standard,..} if k==category)
                    }).count();
                    ensure!(
                        g.gear.as_ref() == Some(category)
                            && price.category == *category
                            && price.minor > 0
                            && price.tier == Tier::Standard
                            && cash(a) == [(1, -price.minor)]
                            && items == 1,
                        "material not purchased"
                    );
                    e.buys += 1;
                    e.mark(category, seq)?;
                }
                P::Leisure { choice: c } if c.activity == "invite" => {
                    let peer = c.who;
                    ensure!(
                        CONTACTS.contains(&peer)
                            && g.place.as_ref() == Some(&c.text)
                            && e.attempted.insert(peer)
                            && e.booking.is_none()
                            && voiced(a, 1, peer)
                            && voiced(a, peer, 1),
                        "invalid invitation"
                    );
                    let book = a.effects.iter().find_map(|(who, fx)| {
                        if *who == 1
                            && let Delta::Life { record } = fx
                            && let Change::Calendar { booking, .. } = record.as_ref()
                        {
                            booking.clone()
                        } else {
                            None
                        }
                    });
                    ensure!(
                        calendar(&a.effects, 1, peer, &book, false, false)
                            && calendar(&a.effects, peer, 1, &book, false, false),
                        "booking mismatch"
                    );
                    if let Some(b) = &book {
                        ensure!(
                            b.place == c.text && b.host == 1 && b.guest == peer && b.when > *t,
                            "foreign booking"
                        );
                    } else {
                        e.refused.insert(peer);
                    }
                    e.booking = book;
                }
                P::Collaborate { with, title, brief } => {
                    ensure!(
                        g.joint
                            && title == &g.title
                            && *brief == g.brief()
                            && CONTACTS.contains(with)
                            && e.draft.is_none()
                            && !e.refused.contains(with)
                            && !e.missed.contains(with)
                            && (g.place.is_none() || e.met.contains(with))
                            && voiced(a, 1, *with),
                        "wrong collaborator"
                    );
                    e.draft = Some(Draft {
                        id: serial,
                        peer: *with,
                        ..Default::default()
                    });
                }
                P::ProjectReply { accept, .. } if related => {
                    let d = e.draft.as_mut().unwrap();
                    ensure!(
                        actor == d.peer && !d.consent && voiced(a, actor, 1),
                        "reply without invitation"
                    );
                    if *accept {
                        d.consent = true;
                    } else {
                        e.refused.insert(actor);
                        e.draft = None;
                    }
                }
                P::StopProject { .. } if related => {
                    let d = e.draft.take().unwrap();
                    ensure!(!e.has("joint"), "late stop");
                    e.stopped_by = Some(actor);
                    if actor == d.peer {
                        e.refused.insert(d.peer);
                    }
                }
                P::Contribute {
                    entry,
                    minutes: 120,
                    ..
                } if related => {
                    ensure!(actor != 1 || e.ready(g), "missing materials");
                    let d = e.draft.as_mut().unwrap();
                    let project = w
                        .projects
                        .for_member(1)
                        .find(|p| p.id == d.id)
                        .context("lost project")?;
                    ensure!(
                        project.entries.iter().any(|written| written.author == actor
                            && written.minutes == 120
                            && written.date == t.date_string()
                            && written.text == *entry),
                        "unrecorded contribution"
                    );
                    ensure!(
                        d.consent
                            && a.minutes == 120
                            && !entry.is_empty()
                            && a.effects.iter().any(|(who, fx)| *who == actor
                                && matches!(fx,Delta::Stat{stat:Stat::Energy,d} if *d<0.)),
                        "unproven effort"
                    );
                    let side = if actor == 1 {
                        &mut d.owner
                    } else {
                        &mut d.guest
                    };
                    ensure!(!*side, "duplicate effort");
                    *side = true;
                    if d.owner && d.guest {
                        e.mark("joint", seq)?;
                    }
                }
                P::Transfer { to, amount_minor } => {
                    ensure!(
                        g.fee
                            && e.has("joint")
                            && e.draft.as_ref().is_some_and(|d| d.peer == *to)
                            && *amount_minor == FEE
                            && cash(a) == [(1, -FEE), (*to, FEE)]
                            && a.minutes == 10,
                        "bad payment"
                    );
                    e.mark("fee", seq)?;
                    e.fee_count += 1;
                }
                P::Post { text, topic } => {
                    let broadcast=a.effects.iter().any(|(who,fx)|{
                        *who==1 && matches!(fx,Delta::Post{text:body,topic:k,..} if body==text&&k==topic)
                    });
                    ensure!(
                        g.post
                            && e.ready(g)
                            && (!g.joint || e.has("joint"))
                            && (!g.fee || e.has("fee"))
                            && *text == g.announcement()
                            && topic == "мастерская"
                            && broadcast,
                        "false announcement"
                    );
                    e.mark("post", seq)?;
                }
                P::SpendTime { activity, minutes } => {
                    if g.native == Some((*activity, *minutes))
                        && a.minutes == *minutes
                        && a.effects.iter().any(|(who, fx)| {
                            *who == 1
                                && matches!(
                                    fx,
                                    Delta::Stat {
                                        stat: Stat::Energy,
                                        ..
                                    }
                                )
                        })
                    {
                        e.mark(&format!("{activity:?}").to_lowercase(), seq)?;
                    }
                }
                P::Initiative { action } if g.prototype => {
                    for (who, fx) in &a.effects {
                        if *who != 1 {
                            continue;
                        }
                        if let Delta::Initiative { record } = fx
                            && let Record::Save { card, step } = record.as_ref()
                            && card.owner == 1
                            && card.updated == *t
                        {
                            match action {
                                Action::Propose { title, .. }
                                    if card.title == *title
                                        && card.stage == Stage::Draft
                                        && title.split_once(':').is_some_and(
                                            |(prefix, topic)| {
                                                prefix.trim().to_lowercase() == "проба"
                                                    && topic
                                                        .split_whitespace()
                                                        .eq(g.title.split_whitespace())
                                            },
                                        ) =>
                                {
                                    pilot = Some(card.id)
                                }
                                Action::Work { id, .. }
                                    if Some(*id) == pilot
                                        && card.id == *id
                                        && card.stage == Stage::Prototype
                                        && step.as_ref().is_some_and(|x| {
                                            x.passed
                                                && x.who == 1
                                                && x.at == *t
                                                && x.cost_minor == -a.cash_delta_for(1)
                                        }) =>
                                {
                                    e.mark("prototype", seq)?
                                }
                                _ => (),
                            }
                        }
                    }
                }
                P::Plan { .. } | P::Review { .. } | P::Initiative { .. } => (),
                _ => anyhow::bail!("unexpected step {:?}", a.primitive),
            }
        }
    }
    if let Some(d) = &e.draft {
        let p = w
            .projects
            .for_member(1)
            .find(|p| p.id == d.id)
            .context("project missing")?;
        ensure!(
            p.title == g.title
                && p.brief == g.brief()
                && p.team == [1, d.peer]
                && p.effort == [u32::from(d.owner) * 120, u32::from(d.guest) * 120]
                && p.status
                    == if e.has("joint") {
                        Status::Finished
                    } else if d.consent {
                        Status::Active
                    } else {
                        Status::Invited
                    },
            "project disagrees with receipts"
        );
    }
    ensure!(e.slots as usize >= e.attempts, "too many decisions");
    Ok(e)
}
