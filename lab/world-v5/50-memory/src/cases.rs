//! A labelled intervention suite, not a model of message frequencies.
//! Decide the target from the intervention, never from the tested retriever.
use crate::{
    choice::Decision,
    memory::{Card, Key, Kind, Outcome, Reply},
    stage::{act, clock, health, plan, say},
};
use aiworld_core::{life::Choice, model::Primitive, sim::Sim, time::SimTime};
use anyhow::{Result, ensure};

#[derive(Debug, Copy, Clone, PartialEq, Eq)]
pub enum Case {
    Guitar,
    Recover,
    Ill,
    EarlySolo,
    ClosedSolo,
    Practised,
    Confirmed,
    Declined,
    Moved,
    Revoked,
    Conflicting,
    Suspended,
    Ambiguous,
    NoReply,
    Namesake,
    Rumour,
    Correction,
    WrongPlan,
    WrongRevision,
    Private,
    Future,
    Early,
    Close,
    Changed,
    NewSlot,
    SickGuest,
    Expired,
    ForeignNo,
    MistakenQuote,
}
use Case::*;
pub const ALL: [Case; 29] = [
    Guitar,
    Recover,
    Ill,
    EarlySolo,
    ClosedSolo,
    Practised,
    Confirmed,
    Declined,
    Moved,
    Revoked,
    Conflicting,
    Suspended,
    Ambiguous,
    NoReply,
    Namesake,
    Rumour,
    Correction,
    WrongPlan,
    WrongRevision,
    Private,
    Future,
    Early,
    Close,
    Changed,
    NewSlot,
    SickGuest,
    Expired,
    ForeignNo,
    MistakenQuote,
];

pub struct Truth {
    pub decision: Decision,
    pub key: Option<Key>,
    pub kind: Kind,
    pub from: u32,
    pub at: SimTime,
    pub goal: String,
}

impl Truth {
    pub fn matches(&self, c: Card) -> bool {
        (c.key, c.kind, c.from, c.at) == (self.key, self.kind, self.from, self.at)
    }
}

fn tick(s: &mut Sim, n: i64) -> Result<()> {
    let now = s.world.now;
    clock(s, now.plus_minutes(n))
}

fn tell(s: &mut Sim, who: u32, words: &str) -> Result<SimTime> {
    tick(s, 9)?;
    say(s, who, 1, words)?;
    Ok(s.world.now)
}

fn review(s: &mut Sim, change: bool, days: u32) -> Result<()> {
    tick(s, 12)?;
    let a = act(
        s,
        1,
        "Уточнить план",
        Primitive::Review {
            id: 1,
            update: "Изменились обстоятельства".into(),
            next: change.then(|| "Встреча 1.1".into()),
            days,
        },
    )?;
    ensure!(a.ok, "failed to create review: {}", a.note);
    Ok(())
}

fn noise(s: &mut Sim, seed: u64, case: Case, days: u32) -> Result<()> {
    // A mix of empty, light and crowded inboxes. Real judge checks quotas.
    let mut rng = aiworld_core::rng::Rng::keyed(seed, &[50, case as u64, days.into()]);
    let count = rng.range(
        0,
        match days {
            1 => 11,
            7 => 30,
            _ => 61,
        },
    );
    let first = s.world.now;
    for i in 0..count {
        let t = first.plus_minutes(((i + 1) * i64::from(days) * 960) / (count + 1));
        clock(s, t)?;
        let who = 4 + ((seed + i as u64 * 5) % 7) as u32;
        let topic = match rng.range(0, 6) {
            0 => "Библиотека",
            1 => "После работы",
            2 => "Практика на гитаре",
            3 => "Клуб",
            _ => "Встреча после работы",
        };
        let (from, to) = if i % 5 == 4 { (1, who) } else { (who, 1) };
        let words = format!("{topic}: группа{i} афиша{seed}-{i} зал{i}");
        say(s, from, to, &words)?;
    }
    Ok(())
}

pub fn arrange(s: &mut Sim, case: Case, days: u32) -> Result<Truth> {
    use Decision::*;
    use Kind::{Attempt, Closed, Open, Received, Recovered};
    let seed = s.world.seed;
    let start = s.world.now;
    let shared = !matches!(
        case,
        Guitar | Recover | Ill | EarlySolo | ClosedSolo | Practised
    );
    let due = match case {
        EarlySolo | Early => days + 1,
        _ => days,
    };
    plan(s, due, shared)?;
    let goal = s.world.agendas[&1].active[0].goal.clone();
    let mut truth = Truth {
        decision: if shared { Verify } else { Practice },
        key: Some(Key(1, 0)),
        kind: Open,
        from: 1,
        at: start,
        goal,
    };
    let yes = "Встреча 1.0: буду";
    let no = "Встреча 1.0: отказываюсь";
    let mut reply = |s: &mut Sim, from: u32, words: &str, r: Reply, d: Decision| -> Result<()> {
        truth.at = tell(s, from, words)?;
        truth.from = from;
        truth.kind = Received(r);
        truth.decision = d;
        Ok(())
    };
    match case {
        Guitar | NoReply => {}
        EarlySolo => truth.decision = Wait,
        Recover | Case::Ill => {
            tick(s, 5)?;
            health(s, true)?;
            if case == Recover {
                tick(s, 180)?;
                health(s, false)?
            }
            truth.at = s.world.now;
            truth.kind = if case == Recover {
                Recovered
            } else {
                Kind::Ill
            };
            truth.key = None;
            truth.decision = if case == Recover { Practice } else { Rest };
        }
        ClosedSolo | Close => {
            review(s, false, 0)?;
            truth.at = s.world.now;
            truth.kind = Closed;
            truth.decision = Stop;
        }
        Practised => {
            tick(s, 60)?;
            let a = act(
                s,
                1,
                "Шаг 1.0",
                Choice {
                    activity: "practice".into(),
                    subject: "music".into(),
                    ..Default::default()
                }
                .primitive(),
            )?;
            ensure!(a.ok, "early practice rejected: {}", a.note);
            truth.at = s.world.now;
            truth.kind = Attempt(Outcome::Practised);
            truth.decision = Settle(Outcome::Practised);
        }
        Confirmed => reply(s, 2, yes, Reply::Yes, Go)?,
        Declined => reply(s, 2, no, Reply::No, Respect)?,
        Moved => reply(
            s,
            2,
            "Встреча 1.0: давай на два дня позже",
            Reply::Later,
            Move,
        )?,
        Revoked => {
            tell(s, 2, yes)?;
            reply(
                s,
                2,
                "Встреча 1.0: отзываю согласие",
                Reply::Withdraw,
                Respect,
            )?;
        }
        Conflicting => {
            reply(s, 2, no, Reply::No, Respect)?;
            tell(s, 2, yes)?;
        }
        Suspended => {
            tell(s, 2, yes)?;
            reply(s, 2, no, Reply::No, Respect)?;
        }
        Ambiguous => {
            tell(s, 2, yes)?;
            reply(
                s,
                2,
                "Встреча 1.0: пожалуй, надо уточнить",
                Reply::Unknown,
                Verify,
            )?;
        }
        Namesake => {
            tell(s, 3, yes)?;
        }
        Rumour => reply(
            s,
            3,
            "Встреча 1.0: говорят, Саша придёт",
            Reply::Report,
            Verify,
        )?,
        Correction => {
            tell(s, 3, "Встреча 1.0: говорят, Саша придёт")?;
            reply(
                s,
                3,
                "Встреча 1.0: поправка: я не знаю",
                Reply::RetractReport,
                Verify,
            )?;
        }
        WrongPlan => {
            tell(s, 2, "Встреча 2.0: буду")?;
        }
        WrongRevision => {
            tell(s, 2, "Встреча 1.1: буду")?;
        }
        Private => {
            say(s, 2, 3, yes)?;
        }
        Future => {}
        Early => reply(s, 2, yes, Reply::Yes, Wait)?,
        Changed | NewSlot => {
            tell(s, 2, no)?;
            review(s, true, days)?;
            truth.key = Some(Key(1, 1));
            truth.kind = Kind::Changed;
            truth.at = s.world.now;
            if case == NewSlot {
                truth.at = tell(s, 2, "Встреча 1.1: буду")?;
                truth.kind = Received(Reply::Yes);
                truth.from = 2;
                truth.decision = Go;
            }
        }
        SickGuest => {
            reply(s, 2, yes, Reply::Yes, Decline)?;
            tick(s, 20)?;
            health(s, true)?;
        }
        Expired => reply(s, 2, yes, Reply::Yes, Verify)?,
        ForeignNo => {
            reply(s, 2, yes, Reply::Yes, Go)?;
            tell(s, 3, no)?;
        }
        MistakenQuote => reply(
            s,
            2,
            "Встреча 1.0: буду? нет, цитирую",
            Reply::Unknown,
            Verify,
        )?,
    }
    noise(s, seed, case, days)?;
    // A private message never addressed to the observer, even in empty cases.
    say(s, 4, 5, "Встреча 1.0: закрытая пометка PRIVATE-50")?;
    let at = start.plus_days(i64::from(days)).plus_minutes(60);
    clock(s, at)?;
    if case == Expired {
        tick(s, 300)?
    }
    if case == Future {
        // R6 explicitly permits resolved actions dated after the visible clock.
        let a = s.act_now(
            2,
            "Ответить",
            vec![Primitive::Message {
                to: 1,
                text: yes.into(),
            }],
            at.plus_minutes(1),
        )?;
        ensure!(a.len() == 1 && a[0].ok, "future mail rejected");
    }
    Ok(truth)
}
