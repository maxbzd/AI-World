//! Single writer on a disposable lab database. No untrusted commands.
//! A recalled approval is a proposal. Recheck independently against current,
//! visible evidence before using time or closing a promise. Never bypass R6.
use crate::{
    choice::{self, Context, Decision, Mode, Query},
    memory::{self, Kind, Outcome, Reply},
    stage,
};
use aiworld_core::{
    life::Choice,
    model::{Primitive, ResolvedAction},
    sim::Sim,
};
use anyhow::{Result, ensure};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Proposal {
    pub q: Query,
    pub decision: Decision,
}

pub fn suggest(s: &Sim, me: u32, id: u32) -> Result<(Proposal, Context)> {
    let now = s.world.now;
    let v = s.world.view(me, now);
    let q = Query::from_view(&v, now, id);
    let memory = memory::read(&s.store.load_events()?, me, now);
    let ctx = choice::retrieve(Mode::Target, s, &v, q, "", &memory)?;
    Ok((
        Proposal {
            q,
            decision: choice::decide(q, ctx),
        },
        ctx,
    ))
}

pub fn apply(s: &mut Sim, proposal: Proposal) -> Result<Option<ResolvedAction>> {
    use Decision::*;
    let Proposal { q, decision } = proposal;
    let me = q.me;
    let r = &s.world.residents[&me];
    let at = s.world.now;
    if !q.active
        || !q.supported
        || r.real
        || !r.alive
        || r.age(at) < 18
        || Query::from_view(&s.world.view(me, at), at, q.key.0) != q
        || matches!(decision, Stop | Wait | Rest | Verify)
    {
        return Ok(None);
    }
    let evidence = memory::read(&s.store.load_events()?, me, at);
    let relevant = || evidence.cards.iter().filter(|c| c.key == Some(q.key));
    if relevant().any(|c| c.from == me && c.pause_review(q.key, at)) {
        return Ok(None);
    }
    let prior = relevant().find_map(|c| match c.kind {
        Kind::Attempt(outcome) if c.from == me => Some(outcome),
        _ => None,
    });
    match (prior, decision) {
        (Some(actual), Settle(expected)) if actual == expected => {}
        (None, Settle(_)) | (Some(_), _) => return Ok(None),
        _ if at < q.due => return Ok(None),
        _ => {}
    }

    // A real person may have withdrawn or changed their mind after retrieval.
    let replies = || {
        evidence.cards.iter().filter(|c| {
            Some(c.from) == q.peer
                && (c.kind == Kind::Unscoped
                    || (c.key == Some(q.key) && matches!(c.kind, Kind::Received(_))))
        })
    };
    let refused = replies().any(|c| matches!(c.kind, Kind::Received(Reply::No | Reply::Withdraw)));
    let last = replies().max_by_key(|c| (c.at, c.local)).map(|c| c.kind);
    if matches!(decision, Go | Move) {
        let required = if decision == Go {
            Reply::Yes
        } else {
            Reply::Later
        };
        if q.ill
            || refused
            || last != Some(Kind::Received(required))
            || at >= q.due.plus_minutes(240)
        {
            return Ok(None);
        }
    }
    let review = |update: &str, next: Option<String>| Primitive::Review {
        id: q.key.0,
        update: update.into(),
        next,
        days: 2,
    };
    let p = match decision {
        Practice if !q.ill && q.peer.is_none() => Choice {
            activity: "practice".into(),
            subject: "music".into(),
            ..Choice::default()
        }
        .primitive(),
        Go => Primitive::Meet {
            who: q.peer.unwrap(),
            place: "студия".into(),
        },
        Move => review(
            "Предлагаю перенести на два дня. Подтверди, пожалуйста",
            Some(format!("Встреча {}.{}", q.key.0, q.key.1 + 1)),
        ),
        Decline if q.ill && q.peer.is_some() && !refused => review("Не смогу прийти", None),
        Respect if refused => review("Понял, не настаиваю", None),
        Settle(result) => review(
            match result {
                Outcome::Practised => "Занятие состоялось",
                Outcome::Met => "Мы встретились",
                Outcome::Missed => "Не удалось встретиться",
                Outcome::Blocked => "Попытка не удалась",
            },
            None,
        ),
        _ => return Ok(None),
    };
    let title = format!("Шаг {}.{}", q.key.0, q.key.1);
    let judged = stage::act(s, me, &title, p)?;
    if matches!(decision, Go | Practice) {
        let (after, _) = suggest(s, me, q.key.0)?;
        ensure!(
            matches!(after.decision, Settle(_)),
            "cannot attribute attempt"
        );
    }
    Ok(Some(judged))
}
