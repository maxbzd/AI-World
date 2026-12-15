//! The reader is trusted to see typed R6 events. The ranker and policy
//! receive ONLY the owner's narrow projection. No cross-owner search.
use aiworld_core::{
    events::Event,
    life::Change,
    model::{Delta, Primitive, ResolvedAction},
    time::SimTime,
};
use serde::Serialize;
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Key(pub u32, pub u32);

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Reply {
    Yes,
    No,
    Later,
    Withdraw,
    Unknown,
    Report,
    RetractReport,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Outcome {
    Practised,
    Met,
    Missed,
    Blocked,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub enum Kind {
    Open,
    Changed,
    Closed,
    ReviewBlocked,
    Ill,
    Recovered,
    Unscoped,
    Received(Reply),
    Attempt(Outcome),
    Other,
}

// An owner-local ordinal counts only observations visible at the cutoff.
// For a received claim "from" is the actual sender, not the alleged source.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Card {
    pub local: usize,
    pub at: SimTime,
    pub from: u32,
    pub key: Option<Key>,
    pub kind: Kind,
}

impl Card {
    pub fn pause_review(self, key: Key, now: SimTime) -> bool {
        use aiworld_core::time::MIN_PER_DAY;
        self.key == Some(key)
            && self.kind == Kind::ReviewBlocked
            && self.at <= now
            && self.at.0.div_euclid(MIN_PER_DAY) == now.0.div_euclid(MIN_PER_DAY)
    }
}

// Explicit lab convention, not a universal language model. One exact sentence.
// Quoted/extended text is not permission. Unknown framed replies require a check.
fn parse(text: &str) -> Option<(Key, Reply)> {
    let (tag, body) = text.strip_prefix("Встреча ")?.split_once(": ")?;
    let (id, step) = tag.split_once('.')?;
    let key = Key(id.parse().ok()?, step.parse().ok()?);
    if tag != format!("{}.{}", key.0, key.1) {
        return None;
    }
    Some((
        key,
        match body {
            "буду" => Reply::Yes,
            "отказываюсь" => Reply::No,
            "давай на два дня позже" => Reply::Later,
            "отзываю согласие" => Reply::Withdraw,
            "говорят, Саша придёт" => Reply::Report,
            "поправка: я не знаю" => Reply::RetractReport,
            _ => Reply::Unknown,
        },
    ))
}

#[derive(Default)]
pub struct Projection {
    pub cards: Vec<Card>,
    // Evaluation bridge only. This is NOT the candidate index.
    // The old interfaces return strings with a date; never guess an ID
    // from similar wording or an ambiguous (same date, same text) line.
    labels: BTreeMap<String, Option<Card>>,
}
impl Projection {
    fn push(&mut self, at: SimTime, from: u32, key: Option<Key>, kind: Kind) -> Card {
        let card = Card {
            local: self.cards.len() + 1,
            at,
            from,
            key,
            kind,
        };
        self.cards.push(card);
        card
    }
    fn label(&mut self, c: Card, s: String) {
        self.labels
            .entry(s)
            .and_modify(|old| {
                if *old != Some(c) {
                    *old = None
                }
            })
            .or_insert(Some(c));
    }
    pub fn link(&self, s: &str) -> Option<Card> {
        self.labels.get(s).copied().flatten()
    }
    fn own_label(&mut self, c: Card, intent: &str, a: &ResolvedAction) {
        let prefix = if a.ok {
            "Действие"
        } else {
            "Отказ"
        };
        let full = format!("{prefix} · {intent} · {}", a.note);
        let date = c.at.date_string();
        self.label(
            c,
            format!("{date} · {}", full.chars().take(400).collect::<String>()),
        );
        self.label(
            c,
            format!(
                "{date} · {prefix} · {} · {}",
                intent.chars().take(100).collect::<String>(),
                a.note.chars().take(340).collect::<String>()
            ),
        );
    }
}

#[derive(Clone, Copy)]
struct Live {
    key: Key,
    at: SimTime,
    to: Option<u32>,
}

fn attempt(who: u32, p: Live, intent: &str, a: &ResolvedAction) -> Option<Outcome> {
    if intent != format!("Шаг {}.{}", p.key.0, p.key.1) {
        return None;
    }
    // The tag binds a lab command, never proves an outcome. R6 also marks
    // a wasted trip as ok. Look for the owner's own interaction effect.
    match (&a.primitive, p.to) {
        (Primitive::Meet { who: peer, .. }, Some(to)) if *peer == to => {
            Some(if !a.ok {
                Outcome::Blocked
            } else if a.effects.iter().any(|(id, d)| {
                *id == who && matches!(d,Delta::Relation{with,d} if *with==to && *d>0.)
            }) {
                Outcome::Met
            } else {
                Outcome::Missed
            })
        }
        (Primitive::Leisure { choice }, None)
            if choice.subject == "music" && choice.activity == "practice" =>
        {
            let session=a.effects.iter().any(|(id,d)| *id==who && matches!(d,Delta::Life{record}
              if matches!(record.as_ref(),Change::Session{entry,..} if entry.activity=="practice" && entry.subject=="music")));
            Some(if a.ok && session {
                Outcome::Practised
            } else {
                Outcome::Blocked
            })
        }
        _ => None,
    }
}

pub fn read(log: &[(SimTime, Event)], me: u32, now: SimTime) -> Projection {
    project(log, me, now, false)
}

/// A/B controls only. Safe to drop after bridging legacy outputs.
pub fn with_labels(log: &[(SimTime, Event)], me: u32, now: SimTime) -> Projection {
    project(log, me, now, true)
}

fn project(log: &[(SimTime, Event)], me: u32, now: SimTime, labels: bool) -> Projection {
    let mut out = Projection::default();
    let mut live = BTreeMap::<u32, Live>::new();
    let mut serial = 0;
    for (at, ev) in log {
        let t = *at;
        if let Event::ActionResolved {
            id,
            intent,
            actions,
        } = ev
        {
            for a in actions {
                // The serial in R6 follows append order, even when clocks cross.
                if *id == me && a.ok && matches!(a.primitive, Primitive::Plan { .. }) {
                    serial += 1
                }
                if t > now {
                    continue;
                }
                if *id == me {
                    let (key, kind) = match &a.primitive {
                        Primitive::Plan { to, .. } if a.ok => {
                            let key = Key(serial, 0);
                            live.insert(
                                serial,
                                Live {
                                    key,
                                    at: t,
                                    to: *to,
                                },
                            );
                            (Some(key), Kind::Open)
                        }
                        Primitive::Review { id, next, .. } if a.ok && live.contains_key(id) => {
                            let mut p = live.remove(id).unwrap();
                            if next.is_some() {
                                p.key.1 += 1;
                                p.at = t;
                                live.insert(*id, p);
                                (Some(p.key), Kind::Changed)
                            } else {
                                (Some(p.key), Kind::Closed)
                            }
                        }
                        Primitive::Review { id, .. } if !a.ok => match live.get(id) {
                            Some(p)
                                if p.at <= t
                                    && intent == &format!("Шаг {}.{}", p.key.0, p.key.1) =>
                            {
                                (Some(p.key), Kind::ReviewBlocked)
                            }
                            _ => (None, Kind::Other),
                        },
                        _ => live
                            .values()
                            .find_map(|&p| {
                                (p.at <= t)
                                    .then(|| attempt(me, p, intent, a))
                                    .flatten()
                                    .map(|outcome| (Some(p.key), Kind::Attempt(outcome)))
                            })
                            .unwrap_or((None, Kind::Other)),
                    };
                    let c = out.push(t, me, key, kind);
                    if labels {
                        out.own_label(c, intent, a)
                    }
                }
                if !a.ok {
                    continue;
                }
                // Only delivered text to this actor. Neither the sender's
                // private intent/note nor messages between third parties.
                for (sender, d) in &a.effects {
                    if let Delta::Message { to, text } = d
                        && *to == me
                        && *sender != me
                    {
                        let (key, kind) = match parse(text) {
                            Some((k, r))
                                if live.get(&k.0).is_some_and(|p| p.key == k && t >= p.at) =>
                            {
                                (Some(k), Kind::Received(r))
                            }
                            Some(_) => (None, Kind::Other),
                            None => (None, Kind::Unscoped),
                        };
                        let c = out.push(t, *sender, key, kind);
                        if !labels {
                            continue;
                        }
                        let line = format!("От #{sender} · {text}");
                        let date = t.date_string();
                        out.label(
                            c,
                            format!(
                                "{date} · От #{sender} · {}",
                                text.chars().take(300).collect::<String>()
                            ),
                        );
                        out.label(
                            c,
                            format!("{date} · {}", line.chars().take(400).collect::<String>()),
                        );
                    }
                }
            }
        }
        if t > now {
            continue;
        }
        if let Event::HealthMonthly { id, new, ended, .. } = ev
            && *id == me
        {
            if !ended.is_empty() {
                out.push(t, me, None, Kind::Recovered);
            }
            if !new.is_empty() {
                out.push(t, me, None, Kind::Ill);
            }
        }
    }
    out
}
