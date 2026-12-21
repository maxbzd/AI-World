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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub saying: Option<String>,
}
impl Form {
    pub fn phrase(&self) -> &str {
        self.saying
            .as_deref()
            .unwrap_or_else(|| self.register.phrase())
    }
    fn public_version(&self, text: &str) -> Option<Form> {
        if text == self.phrase() {
            return Some(self.clone());
        }
        // Ordinary text is not silently reinterpreted as someone's tradition.
        // Explicit bounded public wording, supplied by a simulated bearer, never a private message.
        let body = ["Обычай: ", "Звичай: ", "Custom: "]
            .iter()
            .find_map(|p| text.strip_prefix(p))?;
        if !(2..=72).contains(&body.chars().count())
            || body != body.trim()
            || !body.chars().any(char::is_alphabetic)
            || !body
                .chars()
                .all(|c| c.is_alphanumeric() || " ,.;:!?-ʼ’'«»".contains(c))
        {
            return None;
        }
        Some(Self {
            saying: Some(text.into()),
            ..self.clone()
        })
    }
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
    Published {
        seq: u64,
        post: u32,
        carrier: u64,
        form: Form,
    },
    Heard {
        action_key: u64,
        seq: u64,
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
    published: BTreeMap<u32, (u32, u64, SimTime, Form)>,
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
    let register = register(r, t, matches!(old.channel, Channel::GroupMeeting { .. }));
    let new = Form {
        saying: if register == old.form.register {
            old.form.saying.clone()
        } else {
            None
        },
        register,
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
    if !w.culture.offers.contains_key(&r.id) {
        return None;
    }
    let base = life::culture_habit(w, r, t);
    if original.primitive != base.primitive() {
        return None;
    }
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
    if *at >= t
        || form.founder == to
        || w.culture.offers.get(&to).is_some_and(|row| {
            row.iter().any(|(_, ready, old)| {
                old.form.root == form.root && old.form.founder == form.founder && *ready >= t
            })
        })
    {
        return None;
    }
    let spoken = w
        .culture
        .published
        .iter()
        .filter(|(_, (publisher, pinned, ready, _))| {
            *publisher == from && pinned == carrier && *ready < t
        })
        .max_by_key(|(post, (_, _, ready, _))| (*ready, **post))
        .map(|(_, (_, _, _, f))| f)
        .unwrap_or(form);
    Some(Receipt::Heard {
        action_key: 0,
        seq: w.culture.seq + 1,
        contact: Exposure {
            from,
            to,
            carrier: *carrier,
            form: spoken.clone(),
            channel,
        },
    })
}
// Judge enriches ordinary contacts/posts with experience and relationship history.
// Verify that native tail exactly; never strip it and blindly trust the remainder.
fn bare(w: &World, r: &Resident, t: SimTime, a: &ResolvedAction) -> Option<ResolvedAction> {
    let mut full = a.clone();
    full.culture = None;
    let mut original = full.clone();
    original
        .effects
        .retain(|(_, d)| !matches!(d, Delta::Life { .. }));
    let mut rebuilt = original.clone();
    life::enrich(w, r, t, &mut rebuilt);
    (rebuilt == full).then_some(original)
}
fn action_key(id: u32, t: SimTime, a: &ResolvedAction) -> u64 {
    let mut x = a.clone();
    x.culture = None;
    crate::rng::fnv1a(&serde_json::to_vec(&(id, t, &x)).expect("native action"))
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
                    saying: None,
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
            let full = a;
            let native = bare(w, r, t, a)?;
            let a = &native;
            let other = resident(w, *who, t)?;
            if a.minutes
                != (if r.district == other.district {
                    120
                } else {
                    190
                })
                || a.price.is_some()
                || a.follow_origin.is_some()
                || a.effects.iter().any(|(i, d)| match d {
                    Delta::Cash { amount } => {
                        *i != id || *amount >= 0 || r.district == other.district
                    }
                    Delta::Relation { with, d } => {
                        !((*i == id && *with == *who || *i == *who && *with == id)
                            && (*d == 0.01 || *d == 0.1))
                    }
                    Delta::Stat { stat, d } => {
                        !([id, *who].contains(i)
                            && match stat {
                                crate::model::Stat::Mood => *d == 3.5 || *d == -0.5,
                                crate::model::Stat::Energy => {
                                    *d == if *i == id { -3. } else { -2. }
                                }
                                _ => false,
                            })
                    }
                    Delta::Remember { .. } => *i != *who,
                    _ => true,
                })
                || a.effects.len() != if r.district == other.district { 7 } else { 8 }
            {
                return None;
            }
            if r.away_now(t).is_some() || other.away_now(t).is_some() || r.city != other.city {
                return None;
            }
            let ch = w
                .groups
                .values()
                .find(|g| {
                    g.founded <= t
                        && w.society.may_join(0, g.id, t)
                        && g.members.contains(&id)
                        && g.members.contains(who)
                })
                .map_or(Channel::Meeting, |g| Channel::GroupMeeting { group: g.id });
            let mut receipt =
                contact(w, id, *who, t, ch.clone()).or_else(|| contact(w, *who, id, t, ch))?;
            if let Receipt::Heard {
                action_key: key, ..
            } = &mut receipt
            {
                *key = action_key(id, t, full);
            }
            Some(receipt)
        }
        Primitive::Post { text, topic } => {
            let (carrier, since, form) = w.culture.carriers.get(&id)?;
            let form = form.public_version(text)?;
            let native = bare(w, r, t, a)?;
            let a = &native;
            if *since >= t
                || text != form.phrase()
                || topic != &form.subject
                || a.minutes != 15 + text.chars().count() as i64 / 12
                || a.price.is_some()
                || a.follow_origin.is_some()
            {
                return None;
            }
            let [
                (
                    actor,
                    Delta::Post {
                        id: post,
                        text: actual,
                        topic: key,
                        likes,
                        ..
                    },
                ),
                (
                    m,
                    Delta::Stat {
                        stat: crate::model::Stat::Mood,
                        d,
                    },
                ),
            ] = a.effects.as_slice()
            else {
                return None;
            };
            if *actor != id
                || *m != id
                || *post != w.next_post_id()
                || actual != text
                || key != topic
                || *d != (*likes as f32 / 10.).min(6.) - if *likes == 0 { 1. } else { 0. }
            {
                return None;
            }
            Some(Receipt::Published {
                seq: w.culture.seq + 1,
                post: *post,
                carrier: *carrier,
                form: form.clone(),
            })
        }
        Primitive::Follow { who } => {
            let origin = a.follow_origin.as_ref()?;
            crate::social::reading::check(w, id, t, std::slice::from_ref(a)).ok()?;
            let (carrier, since, form) = w.culture.carriers.get(who)?;
            let (publisher, pinned, ready, printed) = w.culture.published.get(&origin.post)?;
            if publisher != who
                || pinned != carrier
                || *ready > origin.week
                || printed.root != form.root
                || printed.founder != form.founder
                || printed.subject != form.subject
                || printed.seed != form.seed
            {
                return None;
            }
            let p = w.posts.iter().find(|p| {
                p.id == origin.post
                    && p.author == *who
                    && p.at > *since
                    && p.at <= t
                    && p.text == printed.phrase()
                    && p.topic == form.subject
            })?;
            let mut receipt = contact(
                w,
                *who,
                id,
                t,
                Channel::PublicReading {
                    post: p.id,
                    published: p.at,
                },
            )?;
            if let Receipt::Heard {
                action_key: key, ..
            } = &mut receipt
            {
                *key = action_key(id, t, a);
            }
            if let Receipt::Heard { contact, .. } = &mut receipt {
                contact.form = printed.clone();
            }
            Some(receipt)
        }
        _ => None,
    }
}
pub(crate) fn marked(e: &Event) -> bool {
    matches!(e,Event::ActionResolved{actions,..} if actions.iter().any(|a|a.culture.is_some()))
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
    if !marked {
        return Ok(());
    }
    let [a] = actions.as_slice() else {
        anyhow::bail!("№175: неоднозначное действие")
    };
    let expected = if matches!(a.culture, Some(Receipt::Adopt { .. })) {
        ensure!(intent == INTENT, "№175: подмена намерения");
        let r = resident(w, *id, t).ok_or_else(|| anyhow::anyhow!("№175: нет участника"))?;
        let week = w
            .paths
            .get(id)
            .and_then(|p| p.last_week)
            .ok_or_else(|| anyhow::anyhow!("№175: нет недельного решения"))?;
        ensure!(
            week <= t && t.plus_minutes(a.minutes) <= week.plus_days(1),
            "№175: выход за свободный интервал"
        );
        let base = enact(w, r, t, &life::culture_habit(w, r, t));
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
    /// Studio atomically replaces its unplayed draft (including its sequences).
    pub(crate) fn draft_revision(&mut self, n: u64) {
        *self = Self {
            seq: n,
            ..Self::default()
        };
    }
    pub(crate) fn fingerprint(&self) -> Option<u64> {
        if self.carriers.is_empty() && self.offers.is_empty() {
            return None;
        }
        Some(crate::rng::fnv1a(
            &serde_json::to_vec(&(self.seq, &self.carriers, &self.offers, &self.published))
                .expect("serializable culture"),
        ))
    }
    pub fn view(&self, id: u32, now: SimTime) -> serde_json::Value {
        let carrier=self.carriers.get(&id).filter(|(_,ready,_)|*ready<=now).map(|(seq,ready,form)|serde_json::json!({"source_seq":seq,"ready":ready,"phrase":form.phrase(),"form":form}));
        let offers: Vec<_> = self
            .offers
            .get(&id)
            .into_iter()
            .flatten()
            .filter(|(_, ready, _)| *ready <= now && *ready >= now.plus_days(-DAYS))
            .collect();
        serde_json::json!({"actor":id,"minute":now,"carrier":carrier,"heard_not_enacted":offers})
    }
    pub(crate) fn record(&mut self, t: SimTime, ev: &Event) {
        self.seq += 1;
        let Event::ActionResolved { id, actions, .. } = ev else {
            return;
        };
        let [a] = actions.as_slice() else { return };
        match a.culture.as_ref() {
            Some(Receipt::Origin { form }) | Some(Receipt::Adopt { new: form, .. }) => {
                self.carriers
                    .insert(*id, (self.seq, t.plus_minutes(a.minutes), form.clone()));
                self.offers.remove(id);
            }
            Some(Receipt::Published {
                post,
                carrier,
                form,
                ..
            }) => {
                self.published.insert(
                    *post,
                    (*id, *carrier, t.plus_minutes(a.minutes), form.clone()),
                );
                while self.published.len() > 400 {
                    self.published.pop_first();
                }
            }
            Some(Receipt::Heard { contact, .. }) => {
                let row = self.offers.entry(contact.to).or_default();
                row.retain(|(_, _, x)| {
                    x.form.root != contact.form.root || x.form.founder != contact.form.founder
                });
                row.push((self.seq, t.plus_minutes(a.minutes), contact.clone()));
                row.sort_by_key(|(seq, ready, _)| (*ready, *seq));
                if row.len() > 4 {
                    row.remove(0);
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        mind::{Brain, CacheMode},
        mock::MockMind,
        model::GodOp,
        pack::Pack,
        sim::Sim,
    };
    use std::{
        path::{Path, PathBuf},
        sync::atomic::{AtomicUsize, Ordering},
    };
    static N: AtomicUsize = AtomicUsize::new(0);
    struct Dir(PathBuf);
    impl Drop for Dir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }
    fn pack() -> Pack {
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
    }
    fn new(seed: u64) -> (Sim, Dir) {
        let d = Dir(std::env::temp_dir().join(format!(
            "r6cult-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        )));
        std::fs::create_dir(&d.0).unwrap();
        let mut s = Sim::create(
            &d.0.join("w.sqlite"),
            pack(),
            seed,
            8,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap();
        s.culture_enabled = true;
        s.god(
            (1..=8).collect(),
            vec![
                GodOp::MoveCity {
                    city: "kyiv".into(),
                    district: "podilskyi".into(),
                },
                GodOp::SetAge { years: 35 },
                GodOp::SetTrait {
                    name: "openness".into(),
                    value: 0.9,
                },
            ],
            "только вымышленная контрольная группа",
        )
        .unwrap();
        (s, d)
    }
    fn start(s: &mut Sim) -> Event {
        let t = s.world.now;
        let a = s
            .act_now(1, "выучить приём", vec![drill("craft").primitive()], t)
            .unwrap();
        assert!(a[0].ok);
        let (_, e) = s.store.load_events().unwrap().pop().unwrap();
        e
    }
    fn basic(s: &mut Sim) -> Event {
        let t = s.world.start.plus_minutes(180);
        for n in 0..64 {
            let a = s
                .act_now(
                    1,
                    &format!("встреча #{n}"),
                    vec![Primitive::Meet {
                        who: 2,
                        place: "мастерская".into(),
                    }],
                    t,
                )
                .unwrap();
            if a[0]
                .effects
                .iter()
                .any(|(i, d)| *i == 2 && matches!(d, Delta::Relation { .. }))
            {
                let (_, e) = s.store.load_events().unwrap().pop().unwrap();
                return e;
            }
        }
        panic!("no attended meeting")
    }
    #[test]
    fn nonmatching_source_equal_text_and_before_completion_do_not_transfer() {
        let (mut s, _d) = new(175901);
        let e = start(&mut s);
        let t = s.world.start;
        assert!(contact(&s.world, 1, 2, t.plus_minutes(89), Channel::Meeting).is_none());
        let phrase = s.world.culture.carriers[&1].2.register.phrase();
        s.act_now(
            2,
            "пересказ",
            vec![Primitive::Post {
                text: phrase.into(),
                topic: "craft".into(),
            }],
            t.plus_minutes(91),
        )
        .unwrap();
        assert!(!s.world.culture.carriers.contains_key(&2));
        assert!(s.world.culture.offers.is_empty());
        assert!(
            check(&s.world, t, &e).is_err(),
            "duplicate origin must be refused"
        );
    }
    #[test]
    fn preserved_world_rejects_repeated_contact_and_changed_headers() {
        let (mut s, _d) = new(175902);
        start(&mut s);
        let before = s.world.clone();
        let mut e = basic(&mut s);
        let t = s.world.start.plus_minutes(180);
        // Rebuild the exact state immediately before the successful contact, including no-shows.
        let rows = s.store.load_events().unwrap();
        let mut pre = World::default();
        for (at, row) in rows.iter().take(rows.len() - 1) {
            pre.apply(*at, row)
        }
        assert!(check(&pre, t, &e).is_ok());
        assert!(check(&s.world, t, &e).is_err());
        let Event::ActionResolved { actions, .. } = &mut e else {
            panic!()
        };
        let a = &mut actions[0];
        a.minutes = 1;
        assert!(check(&pre, t, &e).is_err());
        let mut other = before;
        other.culture.carriers.get_mut(&1).unwrap().2.seed += 1;
        assert!(check(&other, t, rows.last().map(|p| &p.1).unwrap()).is_err());
    }
    #[test]
    fn old_saves_and_coincident_free_text_are_not_cultural_commands() {
        let (mut s, d) = new(175903);
        s.culture_enabled = false;
        let e = start(&mut s);
        assert!(s.world.culture.carriers.is_empty());
        let mut same = e.clone();
        if let Event::ActionResolved { intent, .. } = &mut same {
            *intent = INTENT.into();
        }
        assert!(check(&s.world, s.world.now, &same).is_ok());
        drop(s);
        assert!(
            Sim::open_saved(
                &d.0.join("w.sqlite"),
                pack(),
                Brain::new(Box::new(MockMind), CacheMode::Record)
            )
            .unwrap()
            .world
            .culture
            .carriers
            .is_empty()
        );
    }
    #[test]
    fn failed_group_access_and_private_read_are_not_exposures() {
        let (mut s, _d) = new(175904);
        start(&mut s);
        let t = s.world.now.plus_minutes(200);
        let a = ResolvedAction::new(Primitive::Meet {
            who: 2,
            place: "".into(),
        });
        assert!(passive(&s.world, 1, t, &a).is_none());
        let mut bare = ResolvedAction::new(Primitive::Follow { who: 1 });
        bare.ok = true;
        assert!(passive(&s.world, 2, t, &bare).is_none());
        assert!(contact(&s.world, 1, 1, t, Channel::Meeting).is_none());
        s.god(vec![1], vec![GodOp::Kill], "уход").unwrap();
        assert!(contact(&s.world, 1, 2, t, Channel::Meeting).is_none());
    }
    #[test]
    fn reading_requires_native_read_receipt_matching_version_and_original_speaker() {
        let (mut s, _d) = new(175905);
        start(&mut s);
        let t = s.world.now;
        let c = &s.world.culture.carriers[&1].2;
        assert!(c.public_version("случайная чужая фраза").is_none());
        assert!(c.public_version("Custom: line\nsecond").is_none());
        let txt = "Звичай: Після ремонту ділимося прийомом".to_owned();
        s.act_now(
            1,
            "публичная форма",
            vec![Primitive::Post {
                text: txt,
                topic: "craft".into(),
            }],
            t.plus_minutes(100),
        )
        .unwrap();
        let p = s.world.posts.last().unwrap();
        let week = t.plus_days(1);
        let at = week.plus_minutes(10);
        s.world.paths.entry(2).or_default().last_week = Some(week);
        let mut a = ResolvedAction::new(Primitive::Follow { who: 1 });
        a.ok = true;
        a.minutes = 2;
        a.effects.push((2, Delta::Follow { target: 1 }));
        a.follow_origin = Some(crate::social::reading::Origin {
            reader: 2,
            author: 1,
            post: p.id,
            published: p.at,
            week,
            decision: format!("follow:2:1:{}:{}:{}:{}", p.id, p.at.0, week.0, at.0),
        });
        assert!(matches!(
            passive(&s.world, 2, at, &a),
            Some(Receipt::Heard {
                contact: Exposure {
                    channel: Channel::PublicReading { .. },
                    ..
                },
                ..
            })
        ));
        a.follow_origin.as_mut().unwrap().post += 1;
        assert!(passive(&s.world, 2, at, &a).is_none());
        a.follow_origin.as_mut().unwrap().post -= 1;
        s.world.posts.last_mut().unwrap().topic = "repair".into();
        assert!(passive(&s.world, 2, at, &a).is_none());
    }
}
