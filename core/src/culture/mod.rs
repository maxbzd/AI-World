//! Fictional oral/recorded traditions. A carrier is not someone who merely said the words.
//! The journal owns every origin, contact and performance; the projection is disposable.
use crate::{
    events::Event,
    life::{self, Choice},
    model::{Delta, Primitive, ResolvedAction},
    time::SimTime,
    world::{Resident, World},
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const INTENT: &str = "Местная традиция · практическое занятие";
const DAYS: i64 = 84;

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Register {
    Workshop,
    Neighbour,
    Lesson,
}
impl Register {
    pub fn phrase(&self) -> &'static str {
        match self {
            Self::Workshop => "Сначала своими руками",
            Self::Neighbour => "Делимся умением",
            Self::Lesson => "Покажи на примере",
        }
    }
}
/// Root is the original native practice, not the words. Different speakers can invent the same words.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Form {
    pub seed: u64,
    pub root: u64,
    pub founder: u32,
    pub subject: String,
    pub register: Register,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "via", rename_all = "snake_case", deny_unknown_fields)]
pub enum Channel {
    Meeting,
    GroupMeeting { group: u32 },
    PublicReading { post: u32, published: SimTime },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Exposure {
    pub from: u32,
    pub to: u32,
    pub carrier: u64,
    pub form: Form,
    pub channel: Channel,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "step", rename_all = "snake_case", deny_unknown_fields)]
pub enum Receipt {
    Origin {
        form: Form,
    },
    Heard {
        contact: Exposure,
    },
    Adopt {
        heard: u64,
        old: Exposure,
        new: Form,
        instead: ChoiceKey,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChoiceKey {
    pub activity: String,
    pub subject: String,
}
#[derive(Clone, Debug, Default)]
pub struct State {
    seq: u64,
    /// One maintained practice and at most four recent distinct offers per resident.
    pub carriers: BTreeMap<u32, (u64, SimTime, Form)>,
    pub offers: BTreeMap<u32, Vec<(u64, SimTime, Exposure)>>,
}
fn resident(w: &World, id: u32, t: SimTime) -> Option<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| !r.real && life::available(r, t))
}
fn register(r: &Resident, t: SimTime, group: bool) -> Register {
    if r.age(t) < 25 {
        Register::Lesson
    } else if group || r.traits.agreeableness >= 0.6 {
        Register::Neighbour
    } else {
        Register::Workshop
    }
}
fn drill(subject: &str) -> Choice {
    Choice {
        activity: "practice".into(),
        subject: subject.to_owned(),
        ..Default::default()
    }
}
fn enact(w: &World, r: &Resident, t: SimTime, c: &Choice) -> ResolvedAction {
    let mut a = ResolvedAction::new(c.primitive());
    life::resolve(w, r, t, r.cash_minor, c, &mut a);
    a
}
// Never form a tradition from a failed drill, a word in an intent, or a forged skill delta.
fn authentic(w: &World, r: &Resident, t: SimTime, a: &ResolvedAction, c: &Choice) -> bool {
    if c.activity != "practice"
        || c.who != 0
        || !c.text.is_empty()
        || !life::SUBJECTS.iter().any(|x| x.0 == c.subject)
    {
        return false;
    }
    let mut copy = a.clone();
    copy.culture = None;
    let native = enact(w, r, t, c);
    native.ok && native.minutes == 90 && native == copy
}
fn propose(
    w: &World,
    r: &Resident,
    t: SimTime,
    original: &ResolvedAction,
) -> Option<(ResolvedAction, Receipt)> {
    let Primitive::Leisure { choice } = &original.primitive else {
        return None;
    };
    if w.culture.carriers.contains_key(&r.id)
        || !original.ok
        || !matches!(choice.activity.as_str(), "series" | "games" | "practice")
        || choice.who != 0
        || !choice.text.is_empty()
        || r.traits.openness < 0.2
        || r.body.energy < 25.
        || w.paths
            .get(&r.id)
            .is_some_and(|p| p.pending.is_some() || p.booking.is_some() || p.study_model)
        || crate::rng::mix(w.seed ^ u64::from(r.id), (t.0 / 10080) as u64) % 3 == 0
    {
        return None;
    }
    let (heard, _, old) = w
        .culture
        .offers
        .get(&r.id)?
        .iter()
        .rev()
        .find(|(_, at, x)| {
            *at < t
                && *at >= t.plus_days(-DAYS)
                && x.to == r.id
                && x.form.founder != r.id
                && (choice.activity != "practice" || choice.subject != x.form.subject)
        })?;
    let new = Form {
        register: register(r, t, matches!(old.channel, Channel::GroupMeeting { .. })),
        ..old.form.clone()
    };
    let a = enact(w, r, t, &drill(&new.subject));
    if !a.ok || a.minutes > original.minutes {
        return None;
    }
    Some((
        a,
        Receipt::Adopt {
            heard: *heard,
            old: old.clone(),
            new,
            instead: ChoiceKey {
                activity: choice.activity.clone(),
                subject: choice.subject.clone(),
            },
        },
    ))
}
/// Only substitutes an unclaimed discretionary slot. Never overrides player, work, sleep or social plans.
pub(crate) fn choose(
    w: &World,
    r: &Resident,
    t: SimTime,
    end: SimTime,
    original: &ResolvedAction,
) -> Option<(ResolvedAction, String)> {
    let r = resident(w, r.id, t)?;
    let (mut a, receipt) = propose(w, r, t, original)?;
    if t.plus_minutes(a.minutes) > end {
        return None;
    }
    a.culture = Some(receipt);
    Some((a, INTENT.into()))
}
fn contact(w: &World, from: u32, to: u32, t: SimTime, channel: Channel) -> Option<Receipt> {
    if from == to || w.culture.carriers.contains_key(&to) {
        return None;
    }
    resident(w, from, t)?;
    resident(w, to, t)?;
    let (carrier, at, form) = w.culture.carriers.get(&from)?;
    if *at >= t || form.founder == to {
        return None;
    }
    Some(Receipt::Heard {
        contact: Exposure {
            from,
            to,
            carrier: *carrier,
            form: form.clone(),
            channel,
        },
    })
}
fn passive(w: &World, id: u32, t: SimTime, a: &ResolvedAction) -> Option<Receipt> {
    if !a.ok {
        return None;
    }
    let r = resident(w, id, t)?;
    match &a.primitive {
        Primitive::Leisure { choice }
            if !w.culture.carriers.contains_key(&id) && authentic(w, r, t, a, choice) =>
        {
            Some(Receipt::Origin {
                form: Form {
                    seed: w.seed,
                    root: w.culture.seq + 1,
                    founder: id,
                    subject: choice.subject.clone(),
                    register: register(r, t, false),
                },
            })
        }
        Primitive::Meet { who, .. }
            if a.effects.iter().any(|(i, d)| {
                *i == id && matches!(d,Delta::Relation{with,d} if with==who && *d>0.)
            }) && a.effects.iter().any(|(i, d)| {
                i == who && matches!(d,Delta::Relation{with,d} if *with==id && *d>0.)
            }) =>
        {
            let other = resident(w, *who, t)?;
            if r.away_now(t).is_some() || other.away_now(t).is_some() || r.city != other.city {
                return None;
            }
            let ch = w
                .groups
                .values()
                .find(|g| g.founded <= t && g.members.contains(&id) && g.members.contains(who))
                .map_or(Channel::Meeting, |g| Channel::GroupMeeting { group: g.id });
            contact(w, id, *who, t, ch.clone()).or_else(|| contact(w, *who, id, t, ch))
        }
        Primitive::Follow { who } => {
            let origin = a.follow_origin.as_ref()?;
            crate::social::reading::check(w, id, t, std::slice::from_ref(a)).ok()?;
            let (_, since, form) = w.culture.carriers.get(who)?;
            let p = w.posts.iter().find(|p| {
                p.id == origin.post
                    && p.author == *who
                    && p.at > *since
                    && p.at <= t
                    && p.text == form.register.phrase()
                    && p.topic == form.subject
            })?;
            contact(
                w,
                *who,
                id,
                t,
                Channel::PublicReading {
                    post: p.id,
                    published: p.at,
                },
            )
        }
        _ => None,
    }
}
pub(crate) fn stamp(w: &World, t: SimTime, ev: &mut Event) {
    if let Event::ActionResolved { id, actions, .. } = ev
        && let [a] = actions.as_mut_slice()
        && a.culture.is_none()
    {
        a.culture = passive(w, *id, t, a);
    }
}
pub(crate) fn check(w: &World, t: SimTime, ev: &Event) -> Result<()> {
    let Event::ActionResolved {
        id,
        intent,
        actions,
    } = ev
    else {
        return Ok(());
    };
    let marked = actions.iter().any(|a| a.culture.is_some());
    if !marked && intent != INTENT {
        return Ok(());
    }
    let [a] = actions.as_slice() else {
        anyhow::bail!("№175: неоднозначное действие")
    };
    let expected = if intent == INTENT {
        let r = resident(w, *id, t).ok_or_else(|| anyhow::anyhow!("№175: нет участника"))?;
        let base = enact(w, r, t, &life::habit(w, r, t));
        let (mut native, tag) = propose(w, r, t, &base)
            .ok_or_else(|| anyhow::anyhow!("№175: нет доступного выбора"))?;
        native.culture = Some(tag.clone());
        ensure!(&native == a, "№175: не совпадают практика и эффекты");
        Some(tag)
    } else {
        passive(w, *id, t, a)
    };
    ensure!(
        expected.is_some() && expected == a.culture,
        "№175: подмена источника, контакта или формы"
    );
    Ok(())
}
impl State {
    pub(crate) fn record(&mut self, t: SimTime, ev: &Event) {
        self.seq += 1;
        let Event::ActionResolved { id, actions, .. } = ev else {
            return;
        };
        let [a] = actions.as_slice() else { return };
        match a.culture.as_ref() {
            Some(Receipt::Origin { form }) | Some(Receipt::Adopt { new: form, .. }) => {
                self.carriers.insert(*id, (self.seq, t, form.clone()));
                self.offers.remove(id);
            }
            Some(Receipt::Heard { contact }) => {
                let row = self.offers.entry(contact.to).or_default();
                row.retain(|(_, _, x)| {
                    x.form.root != contact.form.root || x.form.founder != contact.form.founder
                });
                if row.len() >= 4 {
                    row.remove(0);
                }
                row.push((self.seq, t, contact.clone()))
            }
            _ => {}
        }
    }
}
