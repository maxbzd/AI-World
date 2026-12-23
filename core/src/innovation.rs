//! Local, opt-in methods assembled from real R6 sessions. This index contains public
//! recipes and demand receipts, not copies of diaries, a currency, or a second clock.
use crate::{
    life::{self, Change, Choice, Entry},
    model::{Delta, Primitive, ResolvedAction, Stat},
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const WINDOW: i64 = 84 * MIN_PER_DAY;
const BUILD: i64 = 30;
const STEWARD: i64 = 15;
const USEFUL: f32 = 0.05;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize, PartialOrd, Ord)]
#[serde(rename_all = "snake_case")]
pub enum Format {
    Book,
    Video,
    Practice,
}
impl Format {
    fn parse(s: &str) -> Option<Self> {
        Some(match s {
            "book" => Self::Book,
            "video" => Self::Video,
            "practice" => Self::Practice,
            _ => return None,
        })
    }
    fn name(self) -> &'static str {
        match self {
            Self::Book => "book",
            Self::Video => "video",
            Self::Practice => "practice",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize, PartialOrd, Ord)]
#[serde(deny_unknown_fields)]
pub struct Method {
    pub subject: String,
    pub from: Format,
    pub to: Format,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Receipt {
    Build { method: Method, proof: [SimTime; 3] },
    Use { owner: u32, from: Format },
    Steward,
}
/// The kind of action is independent of its optional evidence field in the
/// event envelope. Removing the receipt cannot silently turn this into leisure.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Build,
    Use { choice: Choice },
    Steward,
}
#[derive(Default, Clone, Debug, Serialize)]
struct Visits {
    last: Option<SimTime>,
    previous: Option<SimTime>,
}
#[derive(Clone, Debug, Serialize)]
pub struct Tool {
    pub method: Method,
    pub city: String,
    pub created: SimTime,
    pub author_minutes: i64,
    pub uses: u32,
    pub useful: u32,
    pub use_minutes: i64,
    visits: BTreeMap<u32, Visits>,
    stewardship: Option<SimTime>,
    last_use: BTreeMap<u32, SimTime>,
}
impl Tool {
    /// Two independent residents with observed improvement; one returned successfully
    /// on another day. Evidence ages out, even when no one opens the report.
    pub fn sustained(&self, t: SimTime) -> bool {
        let mut n = 0;
        let mut repeat = false;
        for v in self.visits.values() {
            if v.last.is_some_and(|d| fresh(t, d)) {
                n += 1;
                repeat |= v.previous.is_some_and(|d| fresh(t, d));
            }
        }
        n >= 2 && repeat
    }
    pub fn sideline(&self, t: SimTime) -> bool {
        self.sustained(t) && self.stewardship.is_some_and(|s| fresh(t, s))
    }
}
#[derive(Clone, Default, Debug, Serialize)]
pub struct Registry {
    pub tools: BTreeMap<u32, Tool>,
}
fn fresh(t: SimTime, d: SimTime) -> bool {
    (0..=WINDOW).contains(&(t.0 - d.0))
}
fn day(t: SimTime) -> i64 {
    t.0.div_euclid(MIN_PER_DAY)
}
fn title(s: &str) -> Option<&'static str> {
    life::SUBJECTS.iter().find(|x| x.0 == s).map(|x| x.1)
}
fn resident_ok(r: &Resident, t: SimTime) -> bool {
    life::available(r, t) && r.age(t) >= 18 && !r.real && r.away_now(t).is_none()
}
fn independent(r: &Resident, a: &Resident) -> bool {
    r.id != a.id
        && ![r.partner, r.mother, r.father].contains(&Some(a.id))
        && ![a.partner, a.mother, a.father].contains(&Some(r.id))
        && ![r.mother, r.father]
            .into_iter()
            .flatten()
            .any(|p| [a.mother, a.father].contains(&Some(p)))
        && !(r.employer.is_some() && r.employer == a.employer)
}
fn history(w: &World, id: u32) -> &[Entry] {
    w.paths.get(&id).map_or(&[], |p| p.history.as_slice())
}
fn weak(e: &Entry) -> bool {
    e.change.is_finite() && e.change <= 0.0 && e.minutes > 0
}
fn lessons(h: &[Entry], t: SimTime) -> impl Iterator<Item = &Entry> {
    h.iter().rev().filter(move |e| {
        e.at < t
            && fresh(t, e.at)
            && Format::parse(&e.activity).is_some()
            && title(&e.subject).is_some()
    })
}
fn proof(h: &[Entry], t: SimTime, m: &Method) -> Option<[SimTime; 3]> {
    if m.from == m.to {
        return None;
    }
    let mut failures =
        lessons(h, t).filter(|e| e.subject == m.subject && e.activity == m.from.name());
    let f = failures.next().filter(|e| weak(e))?;
    let earlier = failures.find(|e| weak(e) && day(e.at) < day(f.at))?;
    let worked = lessons(h, t).find(|e| {
        e.subject == m.subject
            && e.activity == m.to.name()
            && e.at > earlier.at
            && e.change > USEFUL
            && e.change.is_finite()
    })?;
    Some([earlier.at, f.at, worked.at])
}
fn need(h: &[Entry], t: SimTime, s: &str, f: Format) -> bool {
    lessons(h, t)
        .find(|e| e.subject == s && e.activity == f.name())
        .is_some_and(weak)
}
fn public(w: &World, id: u32, r: &Resident, t: SimTime) -> bool {
    let Some(a) = w.residents.get(&id) else {
        return false;
    };
    resident_ok(a, t) && a.city == r.city && (r.id == a.id || independent(r, a))
}
fn eligible(w: &World, r: &Resident, t: SimTime) -> bool {
    resident_ok(r, t)
        && !w.paths.get(&r.id).is_some_and(|p| {
            p.pending.is_some()
                || p.booking.is_some()
                || p.last_session.is_some_and(|s| t.0 - s.0 < MIN_PER_DAY)
        })
}
fn new_method(w: &World, r: &Resident, t: SimTime) -> Option<(Method, [SimTime; 3])> {
    if w.innovation.tools.contains_key(&r.id) {
        return None;
    }
    let h = history(w, r.id);
    for good in lessons(h, t).filter(|e| e.change > USEFUL) {
        for from in [Format::Book, Format::Video, Format::Practice] {
            let m = Method {
                subject: good.subject.clone(),
                from,
                to: Format::parse(&good.activity)?,
            };
            if let Some(p) = proof(h, t, &m)
                && !w
                    .innovation
                    .tools
                    .values()
                    .any(|x| x.city == r.city && x.method == m)
            {
                return Some((m, p));
            }
        }
    }
    None
}
const STEWARD_NOTE: &str = "Проверить работу востребованной местной методики";
const BUILD_NOTE: &str = "Собрать местный инструмент: ";
const USE_NOTE: &str = "Местная методика №";

fn author_action(id: u32, receipt: Receipt) -> ResolvedAction {
    let (text, minutes, op) = match &receipt {
        Receipt::Build { method, .. } => (
            format!(
                "{BUILD_NOTE}{} ({} → {})",
                title(&method.subject).unwrap_or("обучение"),
                method.from.name(),
                method.to.name()
            ),
            BUILD,
            Operation::Build,
        ),
        Receipt::Steward => (STEWARD_NOTE.into(), STEWARD, Operation::Steward),
        Receipt::Use { .. } => unreachable!(),
    };
    let mut a = ResolvedAction::new(Primitive::LocalMethod { action: op });
    a.ok = true;
    a.note = text;
    a.minutes = minutes;
    a.effects = vec![
        (id, life::delta(Change::Busy)),
        (
            id,
            Delta::Stat {
                stat: Stat::Energy,
                d: -2.,
            },
        ),
    ];
    a.innovation = Some(receipt);
    a
}
fn session<'a>(
    a: &'a ResolvedAction,
    id: u32,
    t: SimTime,
    subject: &str,
    target: Format,
) -> Option<&'a Entry> {
    let choice = match &a.primitive {
        Primitive::Leisure { choice }
        | Primitive::LocalMethod { action: Operation::Use { choice } } => choice,
        _ => return None,
    };
    if !a.ok
        || choice.who != 0
        || !choice.text.is_empty()
        || choice.activity != target.name()
        || choice.subject != subject
        || a.price.is_some()
        || a.effects
            .iter()
            .any(|(who, d)| *who != id || matches!(d, Delta::Cash { .. }))
    {
        return None;
    }
    let mut entries = a.effects.iter().filter_map(|(_, d)| match d {
        Delta::Life { record } => match record.as_ref() {
            Change::Session {
                entry,
                skill: Some(_),
                ..
            } => Some(entry),
            _ => None,
        },
        _ => None,
    });
    let e = entries.next()?;
    (entries.next().is_none()
        && e.at == t
        && e.subject == subject
        && e.activity == target.name()
        && e.minutes == a.minutes
        && e.minutes > 0
        && e.change.is_finite())
    .then_some(e)
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Off,
    SelfHelp,
    Tool,
}
impl Mode {
    pub fn env() -> Self {
        match std::env::var("AIWORLD_INNOVATION").as_deref() {
            Ok("tool") => Self::Tool,
            Ok("self-help") => Self::SelfHelp,
            _ => Self::Off,
        }
    }
}

/// The resident has already chosen a free-time activity. Do not invent another
/// appointment, infer a need from a private message, or override a player's order.
pub fn choose(
    w: &World,
    r: &Resident,
    t: SimTime,
    until: SimTime,
    original: &ResolvedAction,
    mode: Mode,
) -> Option<ResolvedAction> {
    if mode == Mode::Off || !original.ok || !eligible(w, r, t) {
        return None;
    }
    let Primitive::Leisure { choice } = &original.primitive else {
        return None;
    };
    if choice.who != 0 || !choice.text.is_empty() {
        return None;
    }
    if matches!(choice.activity.as_str(), "games" | "series" | "phone") && mode == Mode::Tool {
        let receipt = if let Some(x) = w.innovation.tools.get(&r.id) {
            if !x.sustained(t)
                || x.city != r.city
                || x.stewardship.is_some_and(|s| t.0 - s.0 < 28 * MIN_PER_DAY)
            {
                return None;
            }
            Receipt::Steward
        } else {
            let (method, proof) = new_method(w, r, t)?;
            Receipt::Build { method, proof }
        };
        let a = author_action(r.id, receipt);
        return (a.minutes <= original.minutes && t.plus_minutes(a.minutes) <= until).then_some(a);
    }
    let from = Format::parse(&choice.activity)?;
    if !need(history(w, r.id), t, &choice.subject, from) {
        return None;
    }
    if w.paths
        .get(&r.id)
        .and_then(|p| p.skills.get(&choice.subject))
        .is_some_and(|s| s.part > 0 || !s.paused.is_empty())
    {
        return None;
    }
    let candidates = if mode == Mode::SelfHelp {
        vec![(
            None,
            if from == Format::Practice {
                Format::Video
            } else {
                Format::Practice
            },
        )]
    } else {
        w.innovation
            .tools
            .iter()
            .filter_map(|(&owner, x)| {
                (x.created < t
                    && x.city == r.city
                    && x.method.subject == choice.subject
                    && x.method.from == from
                    && public(w, owner, r, t))
                .then_some((Some(owner), x.method.to))
            })
            .collect()
    };
    for (owner, to) in candidates {
        let c = Choice {
            activity: to.name().into(),
            subject: choice.subject.clone(),
            ..Choice::default()
        };
        let mut a = ResolvedAction::new(c.primitive());
        life::resolve(w, r, t, r.cash_minor, &c, &mut a);
        // Actual R6 outcome, not a prediction used for selection. An ineffective
        // session remains charged and visible; never reroll to manufacture a win.
        if session(&a, r.id, t, &choice.subject, to).is_none() || t.plus_minutes(a.minutes) > until
        {
            continue;
        }
        if let Some(owner) = owner {
            mark_use(&mut a, c, owner, from);
        }
        return Some(a);
    }
    None
}

fn mark_use(a: &mut ResolvedAction, choice: Choice, owner: u32, from: Format) {
    a.primitive = Primitive::LocalMethod { action: Operation::Use { choice } };
    a.innovation = Some(Receipt::Use { owner, from });
    a.note = format!("{USE_NOTE}{owner} · {}", a.note);
}

// The earlier, unmerged experiment recorded the ordinary primitive together
// with its receipt. The exact same effects and evidence are still required.
// This conversion is validation-only; do not rewrite historical event rows.
fn legacy(mut a: ResolvedAction) -> ResolvedAction {
    match &a.primitive {
        Primitive::LocalMethod { action: Operation::Build | Operation::Steward } => {
            a.primitive = Primitive::Improvise { wish: a.note.clone() };
        }
        Primitive::LocalMethod { action: Operation::Use { choice } } => {
            a.primitive = choice.primitive();
        }
        _ => {}
    }
    a
}
fn matches_action(a: &ResolvedAction, expected: ResolvedAction) -> bool {
    if matches!(&a.primitive, Primitive::LocalMethod { .. }) {
        a == &expected
    } else {
        a == &legacy(expected)
    }
}

/// Recognize previous-format actions whose receipt disappeared. A name alone
/// is not a marker: Improvise cannot produce the exact Busy/energy bundle,
/// and ordinary book/video/practice sessions have no sourced-note prefix.
/// Keep old worlds and self-help readable without making user text reserved.
fn legacy_without_receipt(w: &World, id: u32, t: SimTime, a: &ResolvedAction) -> bool {
    match &a.primitive {
        Primitive::Improvise { wish } if a.ok && wish == &a.note => {
            let minutes = if wish == STEWARD_NOTE {
                STEWARD
            } else if wish.starts_with(BUILD_NOTE)
                && life::SUBJECTS.iter().any(|(_, name, ..)| {
                    [Format::Book, Format::Video, Format::Practice]
                        .into_iter().any(|from| [Format::Book, Format::Video, Format::Practice]
                            .into_iter().any(|to| from != to && *wish ==
                                format!("{BUILD_NOTE}{name} ({} → {})", from.name(), to.name())))
                })
            {
                BUILD
            } else {
                return false;
            };
            a.minutes == minutes && a.price.is_none() && a.follow_origin.is_none()
                && a.effects == vec![(id, life::delta(Change::Busy)),
                    (id, Delta::Stat { stat: Stat::Energy, d: -2. })]
        }
        Primitive::Leisure { choice } if choice.who == 0 && choice.text.is_empty()
            && Format::parse(&choice.activity).is_some() && title(&choice.subject).is_some() =>
        {
            let Some((raw_owner, _)) = a.note.strip_prefix(USE_NOTE)
                .and_then(|s| s.split_once(" · ")) else { return false; };
            let Ok(owner) = raw_owner.parse::<u32>() else { return false; };
            let Some(r) = w.residents.get(&id) else { return false; };
            let Some(format) = Format::parse(&choice.activity) else { return false; };
            if session(a, id, t, &choice.subject, format).is_none() { return false; }
            let mut expected = ResolvedAction::new(choice.primitive());
            life::resolve(w, r, t, r.cash_minor, choice, &mut expected);
            expected.note = format!("{USE_NOTE}{owner} · {}", expected.note);
            a == &expected
        }
        _ => false,
    }
}

pub fn check(w: &World, id: u32, t: SimTime, actions: &[ResolvedAction]) -> Result<()> {
    for a in actions {
        let Some(receipt) = &a.innovation else {
            ensure!(!matches!(&a.primitive, Primitive::LocalMethod { .. })
                && !legacy_without_receipt(w, id, t, a), "missing innovation receipt");
            continue;
        };
        ensure!(actions.len() == 1, "mixed innovation receipt");
        let r = w
            .residents
            .get(&id)
            .ok_or_else(|| anyhow::anyhow!("unknown innovation actor"))?;
        ensure!(eligible(w, r, t), "ineligible innovation actor");
        match receipt {
            Receipt::Build { method, proof: p } => {
                ensure!(
                    new_method(w, r, t).as_ref() == Some(&(method.clone(), *p)),
                    "duplicate or unsupported recipe"
                );
                ensure!(matches_action(a, author_action(id, receipt.clone())), "wrong setup cost or operation");
            }
            Receipt::Steward => {
                let x = w
                    .innovation
                    .tools
                    .get(&id)
                    .ok_or_else(|| anyhow::anyhow!("missing recipe"))?;
                ensure!(
                    x.city == r.city
                        && x.sustained(t)
                        && !x.stewardship.is_some_and(|s| t.0 - s.0 < 28 * MIN_PER_DAY)
                        && matches_action(a, author_action(id, receipt.clone())),
                    "unsupported stewardship"
                );
            }
            Receipt::Use { owner, from } => {
                let x = w
                    .innovation
                    .tools
                    .get(owner)
                    .ok_or_else(|| anyhow::anyhow!("missing recipe"))?;
                ensure!(
                    x.created < t
                        && x.city == r.city
                        && x.method.from == *from
                        && public(w, *owner, r, t)
                        && need(history(w, id), t, &x.method.subject, *from)
                        && session(a, id, t, &x.method.subject, x.method.to).is_some(),
                    "unsupported use"
                );
                let c = Choice {
                    activity: x.method.to.name().into(),
                    subject: x.method.subject.clone(),
                    ..Default::default()
                };
                let mut expected = ResolvedAction::new(c.primitive());
                life::resolve(w, r, t, r.cash_minor, &c, &mut expected);
                mark_use(&mut expected, c, *owner, *from);
                ensure!(matches_action(a, expected), "changed operation, result or effects");
                ensure!(
                    !x.last_use.get(&id).is_some_and(|s| day(*s) >= day(t)),
                    "duplicate use"
                );
            }
        }
    }
    Ok(())
}

impl Registry {
    pub(crate) fn record(&mut self, id: u32, city: &str, t: SimTime, a: &ResolvedAction) {
        match &a.innovation {
            None => (),
            Some(Receipt::Build { method, .. }) => {
                self.tools.insert(
                    id,
                    Tool {
                        method: method.clone(),
                        city: city.into(),
                        created: t,
                        author_minutes: BUILD,
                        uses: 0,
                        useful: 0,
                        use_minutes: 0,
                        visits: BTreeMap::new(),
                        last_use: BTreeMap::new(),
                        stewardship: None,
                    },
                );
            }
            Some(Receipt::Steward) => {
                if let Some(x) = self.tools.get_mut(&id) {
                    x.author_minutes += STEWARD;
                    x.stewardship = Some(t);
                }
            }
            Some(Receipt::Use { owner, .. }) => {
                if let Some(x) = self.tools.get_mut(owner) {
                    let Some(e) = session(a, id, t, &x.method.subject, x.method.to) else {
                        return;
                    };
                    x.visits
                        .retain(|_, v| v.last.is_some_and(|d| fresh(t, d) || d > t));
                    x.last_use.retain(|_, s| day(*s) >= day(t));
                    x.uses += 1;
                    x.use_minutes += e.minutes;
                    x.last_use.insert(id, t);
                    if e.change > USEFUL {
                        x.useful += 1;
                        if *owner != id {
                            let v = x.visits.entry(id).or_default();
                            v.previous = v.last;
                            v.last = Some(t);
                        }
                    }
                }
            }
        }
    }
    pub fn summaries(&self, t: SimTime) -> Vec<serde_json::Value> {
        self.tools.iter().map(|(id,x)|serde_json::json!({"owner":id,"subject":x.method.subject,"from":x.method.from,"to":x.method.to,"created":x.created,"uses":x.uses,"useful":x.useful,"recent_independent":x.visits.values().filter(|v|v.last.is_some_and(|d|fresh(t,d))).count(),"author_minutes":x.author_minutes,"use_minutes":x.use_minutes,"sustained":x.sustained(t),"active_sideline":x.sideline(t)})).collect()
    }
}
