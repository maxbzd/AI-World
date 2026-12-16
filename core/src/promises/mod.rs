//! Bilateral, opt-in R6 invitations. Never infer consent from a string.
//! The only persisted addition is an optional receipt on a normal action.
use crate::{
    agenda::Agenda,
    judge::Judge,
    life::{self, Booking, Change},
    mind::ReflectResponse,
    model::{Delta, Primitive, ResolvedAction},
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub enum Mode {
    #[default]
    Off,
    /// Keep the original lexical duplicate test, even for a different version.
    Strict,
    /// Only a newly authorized transition is exempt from lexical matching.
    Scoped,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Kind {
    Invite,
    Later,
    Renew,
    Yes,
    No,
    Confirm,
    Respect,
    Expire,
    Cancel,
}

use Kind::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Receipt {
    host: u32,
    guest: u32,
    plan: u32,
    version: u32,
    when: SimTime,
    kind: Kind,
}

fn day(t: SimTime) -> i64 {
    t.0.div_euclid(MIN_PER_DAY)
}

fn occupied(w: &World, id: u32) -> bool {
    w.paths.get(&id).is_some_and(|p| p.booking.is_some())
}

impl Receipt {
    fn invite(w: &World, host: u32, guest: u32, now: SimTime) -> Option<Self> {
        let h = w.residents.get(&host)?;
        let g = w.residents.get(&guest)?;
        // The normal Plan judge requires prior contact. Do not unilaterally
        // introduce strangers; their unmodified R6 path remains a control.
        if host == guest
            || h.real
            || g.real
            || occupied(w, host)
            || !(h.relations.contains_key(&guest) || h.threads.contains_key(&guest))
        {
            return None;
        }
        Some(Self {
            host,
            guest,
            plan: w.agendas.get(&host).map_or(Some(1), Agenda::next_id)?,
            version: 0,
            when: SimTime((day(now) + 2) * MIN_PER_DAY + 18 * 60),
            kind: Invite,
        })
    }

    fn with(self, kind: Kind) -> Self {
        Self { kind, ..self }
    }

    fn renew(self) -> Self {
        Self {
            when: self.when.plus_days(2),
            version: self.version + 1,
            kind: Renew,
            ..self
        }
    }

    fn key(self) -> (u32, u32) {
        (self.host, self.plan)
    }

    fn title(self) -> String {
        format!("Встреча {}.{}", self.plan, self.version)
    }

    fn reply(self) -> bool {
        matches!(self.kind, Later | Yes | No)
    }

    fn action(self, now: SimTime) -> Primitive {
        let title = self.title();
        match self.kind {
            Invite => Primitive::Plan {
                goal: format!("Прогулка №{} с #{} в 18:00", self.plan, self.guest),
                next: title,
                days: 2,
                to: Some(self.guest),
            },
            Later | Yes | No => {
                let answer = match self.kind {
                    Yes => "буду",
                    No => "отказываюсь",
                    _ => "давай на два дня позже",
                };
                Primitive::Message {
                    to: self.host,
                    text: format!("{title}: {answer}"),
                }
            }
            kind => Primitive::Review {
                id: self.plan,
                update: match kind {
                    Renew => "Предлагаю новую дату, подтверди её отдельно",
                    Confirm => "Подтверждение получено, встреча в календаре",
                    Respect => "Понял, не настаиваю",
                    Cancel => "На другое число не получается",
                    Expire => "Не успели договориться, встречу не назначаю",
                    _ => unreachable!(),
                }
                .into(),
                next: (kind == Renew).then_some(title),
                days: if kind == Renew {
                    (day(self.when) - day(now)) as u32
                } else {
                    0
                },
            },
        }
    }

    // Validate again at execution, without trusting an earlier suggestion.
    fn allowed(self, w: &World, id: u32, now: SimTime) -> bool {
        if !w
            .residents
            .get(&id)
            .is_some_and(|r| life::available(r, now) && !r.real)
        {
            return false;
        }
        if self.kind == Invite {
            return self.host == id && Self::invite(w, id, self.guest, now) == Some(self);
        }
        let Some(p) = w.promises.0.get(&self.key()) else {
            return false;
        };
        if p.sent > now || p.paused(id, now) {
            return false;
        }
        if self.reply() {
            id == self.guest
                && self == p.request.with(self.kind)
                && p.answer.is_none()
                && now < p.expires()
                && (self.kind != Later || self.version == 0)
        } else {
            id == self.host && p.review(now, occupied(w, id)) == Some(self)
        }
    }

    fn resolve(
        self,
        judge: &Judge<'_>,
        w: &World,
        id: u32,
        now: SimTime,
        mode: Mode,
    ) -> Option<ResolvedAction> {
        if mode == Mode::Off || !self.allowed(w, id, now) {
            return None;
        }
        let p = self.action(now);
        // Calendar capacity is a judge constraint, not an input about another
        // person's schedule in the guest's decision.
        let duplicate = self.kind == Invite
            && w.promises.0.values().any(|p| {
                let r = p.request;
                p.sent <= now
                    && r.when == self.when
                    && ((r.host, r.guest) == (self.host, self.guest)
                        || (r.host, r.guest) == (self.guest, self.host))
            });
        let mut a = if duplicate
            || self.kind == Yes && (occupied(w, self.host) || occupied(w, self.guest))
        {
            let mut blocked = ResolvedAction::new(p);
            blocked.note = "Не удалось согласовать встречу".into();
            blocked
        } else {
            judge.promise_action(w, id, now, p, mode == Mode::Scoped)
        };
        a.promise = Some(self);
        if a.ok && self.kind == Invite {
            a.effects.push((id, life::delta(Change::Busy)));
        }
        if a.ok && self.kind == Yes {
            let booking = Booking {
                host: self.host,
                guest: self.guest,
                when: self.when,
                place: "прогулка".into(),
            };
            for (me, other) in [(self.host, self.guest), (self.guest, self.host)] {
                a.effects.push((
                    me,
                    life::delta(Change::Calendar {
                        booking: Some(booking.clone()),
                        other,
                        note: format!(
                            "{} · прогулка · {} в 18:00",
                            w.residents[&other].name,
                            self.when.date_string()
                        ),
                        attended: false,
                        failed: false,
                    }),
                ));
            }
        }
        Some(a)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Pending {
    request: Receipt,
    sent: SimTime,
    deadline: SimTime,
    answer: Option<(SimTime, Kind)>,
    failed: Option<(u32, SimTime)>,
    last_delivery: String,
}

impl Pending {
    fn expires(&self) -> SimTime {
        self.deadline.min(self.request.when)
    }

    fn paused(&self, id: u32, now: SimTime) -> bool {
        self.failed
            .is_some_and(|(who, at)| who == id && at <= now && day(at) == day(now))
    }

    fn review(&self, now: SimTime, busy: bool) -> Option<Receipt> {
        let r = self.request;
        match self.answer {
            Some((t, _)) if t > now => None,
            Some((_, Yes)) => Some(r.with(Confirm)),
            Some((_, No)) => Some(r.with(Respect)),
            Some((_, Later)) if !busy && now < self.expires() => Some(r.renew()),
            Some((_, Later)) => Some(r.with(Cancel)),
            None if now >= self.expires() => Some(r.with(Expire)),
            _ => None,
        }
    }
}

/// A disposable projection, never a second persistence layer. A terminal
/// review retires the row, not the immutable events or Calendar entries.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub(crate) struct Ledger(BTreeMap<(u32, u32), Pending>);

impl Ledger {
    // The scheduler may have appended a later action of somebody else's
    // turn already. The old expectations string must not reveal its date.
    pub(crate) fn visible(&self, host: u32, plan: u32, now: SimTime) -> bool {
        self.0.get(&(host, plan)).is_none_or(|p| p.sent <= now)
    }

    pub(crate) fn record(&mut self, id: u32, t: SimTime, a: &ResolvedAction, agenda: &Agenda) {
        if !a.ok {
            if let Some(tag) = a.promise
                && let Some(p) = self.0.get_mut(&tag.key())
            {
                p.failed = Some((id, t));
            }
            return;
        }
        // A regular manual review also supersedes the old version.
        let old = if let Primitive::Review { id: plan, .. } = a.primitive {
            self.0.remove(&(id, plan))
        } else {
            None
        };
        let Some(r) = a.promise else { return };
        let to = if r.reply() { r.host } else { r.guest };
        let text = match &a.primitive {
            Primitive::Message { text, .. } => text,
            _ => &a.note,
        };
        if !a.effects.iter().any(|(who, d)| {
            *who == id
                && matches!(d, Delta::Message{to:target,text:body} if *target==to && body==text)
        }) {
            return;
        }
        if r.reply() {
            if let Some(p) = self.0.get_mut(&r.key())
                && r.guest == id
                && p.request.with(r.kind) == r
                && p.answer.is_none()
                && p.sent <= t
                && t < p.expires()
                && r.action(t) == a.primitive
            {
                p.answer = Some((t, r.kind));
                p.last_delivery = text.clone();
            }
        } else if r.host == id
            && (r.kind == Invite
                || r.kind == Renew && old.is_some_and(|p| p.review(t, false) == Some(r)))
            && let Some(plan) = agenda.active.iter().find(|p| p.id == r.plan)
            && plan.to == Some(r.guest)
            && plan.steps == r.version
            && plan.next == r.title()
            && day(plan.due) == day(r.when)
            && r.action(t) == a.primitive
        {
            self.0.insert(
                r.key(),
                Pending {
                    request: r,
                    sent: t,
                    deadline: plan.due,
                    answer: None,
                    failed: None,
                    last_delivery: text.clone(),
                },
            );
        }
    }

    fn choose(&self, w: &World, id: u32, now: SimTime) -> Option<Receipt> {
        let me = w.residents.get(&id)?;
        self.0
            .values()
            .filter_map(|p| {
                let r = p.request;
                if p.sent > now || p.paused(id, now) {
                    return None;
                }
                let picked = if id == r.host {
                    p.review(now, occupied(w, id))?
                } else if id == r.guest && p.answer.is_none() && now < p.expires() {
                    // Only a delivered proposal and my own state are inputs.
                    let answer = if occupied(w, id) {
                        No
                    } else {
                        match life::invitation_reply(w, me, r.host, now) {
                            life::InvitationReply::Yes => Yes,
                            life::InvitationReply::Later if r.version == 0 => Later,
                            _ => No,
                        }
                    };
                    r.with(answer)
                } else {
                    return None;
                };
                Some((p.expires(), picked))
            })
            .min_by_key(|(at, _)| *at)
            .map(|(_, r)| r)
    }
}

// Replace only the generic reply to this very delivery. Another line of
// chat (even with the same person, or with a namesake) still gets a turn.
fn redundant_reply(
    w: &World,
    id: u32,
    now: SimTime,
    r: Receipt,
    resp: &ReflectResponse,
) -> Option<usize> {
    let p = w.promises.0.get(&r.key())?;
    let (from, at) = if r.reply() {
        (r.host, p.sent)
    } else {
        (r.guest, p.answer?.0)
    };
    let name = &w.residents.get(&from)?.name;
    let me = &w.residents[&id];
    let last = me.inbox.iter().rev().find(|m| {
        m.at > me.last_read
            && m.at <= now
            && w.residents
                .get(&m.from)
                .is_some_and(|peer| peer.name == *name)
    })?;
    if last.from != from || last.at != at || last.text != p.last_delivery {
        return None;
    }
    let label = format!("reply to {name}");
    resp.intents
        .iter()
        .enumerate()
        .position(|(i, text)| *text == label && resp.actions.get(i).is_none_or(Vec::is_empty))
}

/// Run on the normal MockMind wake-up, not on arrival and not in the sender's
/// turn. Use one of the three intent slots, never displace a full turn.
pub(crate) fn respond(
    mode: Mode,
    judge: &Judge<'_>,
    w: &World,
    id: u32,
    now: SimTime,
    resp: &mut ReflectResponse,
) -> Option<ResolvedAction> {
    if w.promises.0.is_empty() {
        return None;
    }
    // MockMind otherwise postpones a managed plan without reading the reply.
    // Suspend that fallback even if a saved exchange has just been disabled.
    for i in (0..resp.intents.len()).rev() {
        if resp.actions.get(i).is_some_and(|v| {
            matches!(v.as_slice(),
            [Primitive::Review{id:plan,..}] if w.promises.0.contains_key(&(id,*plan)))
        }) {
            resp.intents.remove(i);
            resp.actions.remove(i);
        }
    }
    if mode == Mode::Off {
        return None;
    }
    let next = w.promises.choose(w, id, now)?;
    let replace = redundant_reply(w, id, now, next, resp);
    if resp.intents.len() >= 3 && replace.is_none() {
        return None;
    }
    let a = next.resolve(judge, w, id, now, mode)?;
    if let Some(i) = replace {
        resp.intents.remove(i);
        if i < resp.actions.len() {
            resp.actions.remove(i);
        }
    }
    let label = if next.reply() {
        "Ответить на приглашение"
    } else {
        "Сверить договорённость"
    };
    resp.intents
        .insert(0, format!("{label} · {}", next.title()));
    resp.actions.insert(0, vec![a.primitive.clone()]);
    Some(a)
}

/// Trigger only for an independently selected and validated leisure invite.
/// Discard its *uncommitted* instant answer and both calendar effects.
pub(crate) fn offer(
    mode: Mode,
    judge: &Judge<'_>,
    w: &World,
    id: u32,
    at: SimTime,
    end: SimTime,
    action: &mut ResolvedAction,
) {
    if let Primitive::Leisure { choice } = &action.primitive
        && action.ok
        && choice.activity == "invite"
        && let Some(r) = Receipt::invite(w, id, choice.who, at)
        && let Some(mut a) = r.resolve(judge, w, id, at, mode)
    {
        if at.plus_minutes(a.minutes) > end {
            // Do not reinstate the provisional automatic 'yes' when the
            // real request does not fit the remaining minutes.
            a.ok = false;
            a.minutes = 0;
            a.note = "Для приглашения не осталось времени".into();
            a.effects.clear();
        }
        *action = a;
    }
}
