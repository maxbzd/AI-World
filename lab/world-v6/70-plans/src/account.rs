//! Reconstruct resource use and the balance due from real R6 receipts.
//! #55 owns the single-payment rubric. Only opted-in instalments need a
//! separate ordered pass. No forged full receipt is fed back to the engine.
use crate::{
    Config, Event, Goal, Ledger, P,
    engine::{MARK, slot},
    evidence::{self, Log},
    goal::FEE,
};
use aiworld_core::{
    model::{Delta, WakeReason},
    world::World,
};
use anyhow::{Result, ensure};
use serde::Serialize;

/// Occupied calendar time, not a second charge against the game clock.
/// Count even the slots lost to a no-show.
pub const MEETING: i64 = 45 * 2;
/// R6 message length <= 400, 3 + length / 30, including a reply or closure.
pub const MAIL: i64 = 16;
pub const FIRST: i64 = 600;

#[derive(Debug, Serialize, PartialEq)]
pub struct Account {
    pub ledger: Ledger,
    pub calendar: i64,
    pub peer_commands: usize,
    pub minutes: i64,
    pub reserved: i64,
    pub fee_paid: i64,
    pub remaining_fee: i64,
}

impl Account {
    pub fn next_amount(&self, split: bool) -> i64 {
        if split && self.fee_paid == 0 {
            FIRST
        } else {
            FEE - self.fee_paid
        }
    }
}

fn parts(cfg: &Config, g: &Goal, log: &Log, w: &World) -> Result<(Ledger, i64)> {
    let mut retained = Vec::new();
    let mut seqs = Vec::new();
    let mut payments = Vec::new();
    for (i, (t, event)) in log.iter().enumerate() {
        if let Event::ActionResolved {
            id: 1,
            intent,
            actions,
        } = event
            && intent == MARK
            && actions
                .iter()
                .any(|a| matches!(a.primitive, P::Transfer { .. }))
        {
            ensure!(cfg.spend && g.fee && actions.len() == 1 && i > 0);
            ensure!(matches!(&log[i-1],
                (at,Event::Reflected{id:1, reason:WakeReason::Weekly, intents, source:Some(name),..})
                if at == t && *at <= w.now && intents == &[MARK] && name == "lab55"));
            payments.push((i + 1, *t, &actions[0]));
        } else {
            seqs.push(i + 1);
            retained.push((*t, event.clone()));
        }
    }
    // All non-transfer events keep their order. Check the announcement
    // dependency below using the ORIGINAL sequence numbers.
    let mut without_fee = g.clone();
    without_fee.fee = false;
    let mut e = evidence::read(&without_fee, &retained, w, cfg.spend)?;
    for n in e.proof.values_mut() {
        *n = seqs[*n - 1];
    }
    for (n, ..) in &mut e.links {
        *n = seqs[*n - 1];
    }
    let mut paid = 0;
    for (seq, at, a) in payments {
        let P::Transfer { to, amount_minor } = a.primitive else {
            unreachable!()
        };
        ensure!(
            e.proof.get("joint").is_some_and(|n| *n < seq)
                && e.draft.as_ref().is_some_and(|d| d.peer == to)
                && paid < FEE
                && amount_minor == if paid == 0 { FIRST } else { FEE - FIRST },
            "unapproved transfer"
        );
        e.links.push((seq, at.0, 1, a.note.clone()));
        e.attempts += 1;
        if !a.ok {
            ensure!(a.effects.is_empty() && a.minutes == 0);
            continue;
        }
        let cash: Vec<_> = a
            .effects
            .iter()
            .filter_map(|(id, fx)| match fx {
                Delta::Cash { amount } => Some((*id, *amount)),
                _ => None,
            })
            .collect();
        ensure!(
            cash == [(1, -amount_minor), (to, amount_minor)] && a.minutes == 10,
            "instalment does not balance"
        );
        e.minutes += a.minutes;
        e.paid += amount_minor;
        paid += amount_minor;
        e.fee_count += 1;
        if paid == FEE {
            e.proof.insert("fee".into(), seq);
        }
    }
    ensure!(
        e.proof
            .get("post")
            .is_none_or(|n| e.proof.get("fee").is_some_and(|fee| fee < n)),
        "announcement before full fee"
    );
    e.links.sort_by_key(|r| r.0);
    Ok((e, paid))
}

pub fn read(cfg: &Config, g: &Goal, log: &Log, w: &World) -> Result<Account> {
    let (mut e, fee_paid) = if cfg.split {
        parts(cfg, g, log, w)?
    } else {
        let e = evidence::read(g, log, w, cfg.spend)?;
        let paid = if e.has("fee") { FEE } else { 0 };
        (e, paid)
    };
    // The V5 proof reader skips failed peer actions. They do not prove
    // consent or work, but they are attempts. Match by native project id,
    // not by text or merely by the identity of the coauthor.
    let mut projects = std::collections::BTreeMap::new();
    let mut serial = 0;
    for (i, (at, ev)) in log.iter().enumerate() {
        let Event::ActionResolved {
            id,
            intent,
            actions,
        } = ev
        else {
            continue;
        };
        for a in actions {
            if let P::Collaborate { with, .. } = a.primitive
                && a.ok
            {
                serial += 1;
                if *id == 1 && intent == MARK {
                    projects.insert(serial, with);
                }
            }
            if !a.ok
                && let P::ProjectReply { project, .. }
                | P::Contribute { project, .. }
                | P::StopProject { project } = a.primitive
                && projects.get(&project) == Some(id)
            {
                // All rejected project primitives in this engine cost zero.
                // A change to that contract must be reviewed, not guessed.
                ensure!(a.minutes == 0 && a.effects.is_empty());
                e.links.push((i + 1, at.0, *id, a.note.clone()));
            }
        }
    }
    e.links.sort_by_key(|link| link.0);
    let remaining_fee = if g.fee && e.has("joint") {
        FEE - fee_paid
    } else {
        0
    };
    let mut seen = std::collections::BTreeSet::new();
    let mut calendar = 0;
    let mut cash = 0;
    let mut peer_commands = 0;
    for (seq, _, _, _) in &e.links {
        match &log[*seq - 1].1 {
            Event::ActionResolved { id, actions, .. } => {
                ensure!(actions.len() == 1, "ambiguous event attribution");
                let a = &actions[0];
                ensure!(a.minutes >= 0);
                if *id == 1 {
                    let at = log[*seq - 1].0;
                    ensure!(
                        seen.insert(at.0) && (1..=e.slots).any(|i| slot(w.start, i) == at),
                        "not one command per window"
                    );
                } else {
                    peer_commands += 1;
                    ensure!(matches!(
                        a.primitive,
                        P::ProjectReply { .. } | P::Contribute { .. } | P::StopProject { .. }
                    ));
                }
                for (who, fx) in &a.effects {
                    if let Delta::Cash { amount } = fx
                        && *amount < 0
                    {
                        ensure!(*who == 1 && *id == 1);
                        cash = i64::checked_sub(cash, *amount)
                            .ok_or_else(|| anyhow::anyhow!("cash overflow"))?;
                    }
                }
            }
            Event::Effects { cause, .. } if cause == "Встреча" => calendar += MEETING,
            _ => anyhow::bail!("not a linked receipt"),
        }
    }
    ensure!(
        cash == e.paid && cash <= cfg.kopecks,
        "cash limit or ledger mismatch"
    );
    ensure!(
        seen.len() == e.attempts && e.attempts <= cfg.commands,
        "command limit"
    );
    let minutes = e.minutes + e.failed_minutes + e.peer_minutes + calendar;
    let mut reserved = if e.booking.is_some() { MEETING } else { 0 };
    if let Some(d) = &e.draft {
        if !d.consent {
            reserved += MAIL;
        }
        if !d.guest {
            reserved += 120;
        }
    }
    ensure!(
        minutes + reserved <= cfg.minutes,
        "time limit including commitments"
    );
    Ok(Account {
        ledger: e,
        minutes,
        reserved,
        calendar,
        peer_commands,
        fee_paid,
        remaining_fee,
    })
}
