//! Finite, deterministic policy for the existing offline mind. A noisy
//! contact or a lone expense is not a mandate to write an app.
use super::Command::*;
use super::*;
use crate::rng::mix;
const NEEDS: [Feature; 3] = [Feature::Booking, Feature::Budget, Feature::ShortText];

impl World {
    pub(super) fn product_choice(
        &self,
        me: Rid,
        t: SimTime,
        policy: Policy,
    ) -> Option<(Id, Command)> {
        let reg = &self.founders;
        let person = &self.residents[&me];
        let draw = |salt: u64| mix(self.seed ^ salt, mix(me as u64, t.0 as u64)) % 100;
        if person.body.energy < 24. || draw(7) >= 68 {
            return None;
        }
        let skill = life::effective(self, person, "coding", t);
        let eligible = |f: Feature| reg.evidence(me, f, t.0).len() >= 2;
        let need = NEEDS.into_iter().find(|&f| {
            eligible(f)
                && reg
                    .deferred
                    .get(&(me, f))
                    .is_none_or(|last| t.0 - *last >= 42 * DAY)
        });
        let busy = self.paths.get(&me).is_some_and(|p| p.booking.is_some());
        let mut owns = false;
        for (&id, a) in &reg.apps {
            let status = a.status(self);
            if matches!(status, Status::Closed | Status::Paused) {
                continue;
            }
            if a.owner(self) == Some(me) {
                owns = true;
                let age = t.0 - a.since;
                let live = status == Status::Live;
                let active = a.active(self, t.0, 30);
                let funds = a
                    .spec
                    .business_id
                    .map_or(person.cash_minor, |b| self.businesses[&b].cash_minor);
                if !live {
                    if age >= 240 * DAY || age >= 112 * DAY && a.tested.is_empty() {
                        return Some((id, Close));
                    }
                    if age < 30 * DAY
                        && a.partners.is_empty()
                        && a.invites.is_empty()
                        && skill < 55.
                    {
                        // Offer a role to a known contact, not the world's hidden best coder.
                        if let Some(&peer) = person
                            .relations
                            .iter()
                            .filter(|&(r, v)| {
                                *r != me
                                    && *v > 0.
                                    && available(self, *r, t)
                                    && !a.members.contains(r)
                                    && !a.declined.contains(r)
                                    && !a.blocked.contains(r)
                            })
                            .max_by(|x, y| x.1.total_cmp(y.1))
                            .map(|x| x.0)
                        {
                            return Some((
                                id,
                                Invite {
                                    resident: peer,
                                    team: true,
                                },
                            ));
                        }
                    }
                    if !a.built() {
                        return Some((id, Contribute));
                    }
                    if !a.tested.is_empty()
                        && funds >= 1000
                        && person
                            .works
                            .iter()
                            .any(|w| w.id == a.work && w.published.is_some_and(|p| p <= t))
                        && a.pilot_passed(self, t)
                    {
                        return Some((id, Release));
                    }
                    if a.tested.is_empty() && a.invites.len() < 3 && a.members.len() < 5 {
                        let candidates: Vec<_> = self
                            .residents
                            .values()
                            .filter(|p| {
                                p.id != me
                                    && available(self, p.id, t)
                                    && p.city == person.city
                                    && !a.members.contains(&p.id)
                                    && !a.declined.contains(&p.id)
                                    && !a.blocked.contains(&p.id)
                                    && !a.invites.contains_key(&p.id)
                            })
                            .map(|p| p.id)
                            .collect();
                        if !candidates.is_empty() {
                            let peer = candidates[(draw(id) as usize) % candidates.len()];
                            return Some((
                                id,
                                Invite {
                                    resident: peer,
                                    team: false,
                                },
                            ));
                        }
                    }
                } else {
                    let elapsed = t.0 - a.editions.last()?.at_minute;
                    if active == 0 && elapsed >= 56 * DAY {
                        return Some((id, Close));
                    }
                    if elapsed >= 28 * DAY && active < 2 && a.editions.len() == 1 && funds >= 500 {
                        let mut changed = a.spec.rules.clone();
                        if changed.audience != Audience::Public {
                            changed.audience = Audience::Public
                        } else if a.has(Feature::ShortText) {
                            changed.lifetime_minutes = Some(14 * 1440)
                        } else {
                            continue;
                        }
                        return Some((id, Update(changed)));
                    }
                }
            } else if let Some(&team) = a.invites.get(&me) {
                let interested = if team {
                    skill > 42. && person.traits.openness > 0.35
                } else {
                    a.spec.rules.capabilities.iter().any(|&f| eligible(f))
                        || person.traits.openness > 0.6
                };
                return Some((
                    id,
                    if interested && a.admits(self, me) {
                        Join
                    } else {
                        Decline
                    },
                ));
            } else if status == Status::Prototype && a.team(self, me) && !a.built() {
                return Some((id, Contribute));
            }
        }
        // A choice to build competes with an actual alternative, not a count
        // of apps sharing the same label. R6 expenses and messages still run.
        if !owns && let Some(f) = need {
            let peers = self.other_apps(me, f);
            // Compare only visible information. Prefer what already works
            // here (including my own membership), not the first assigned ID.
            let existing = peers.into_iter().max_by_key(|id| {
                let a = &reg.apps[id];
                let ready = match f {
                    Feature::ShortText => a
                        .notes
                        .values()
                        .rev()
                        .any(|n| n.author != me && a.readable(self, t.0, Some(me), n)),
                    Feature::Booking => a.slots(self, t, me).iter().any(|s| s.host != me),
                    Feature::Budget => true,
                };
                (
                    ready,
                    a.status(self) == Status::Live,
                    a.members.contains(&me),
                    a.city == person.city,
                    draw(*id),
                )
            });
            let willing = skill >= 36.
                && person.traits.openness > 0.45
                && person.cash_minor >= 12_000
                && person.works.iter().all(|w| w.published.is_some());
            if willing && (existing.is_none() || policy == Policy::Parallel) && draw(57) < 40 {
                let (purpose, base) = match f {
                    Feature::Booking => ("Согласовать общее занятие", "Вместе"),
                    Feature::Budget => ("Проверить запас после обязательных расходов", "Остаток"),
                    Feature::ShortText => (
                        "Поделиться короткой заметкой без долгой подготовки",
                        "Коротко",
                    ),
                };
                let audience = if f == Feature::Budget || person.traits.extraversion > 0.7 {
                    Audience::Public
                } else if person.traits.extraversion < 0.32 {
                    Audience::Invite
                } else {
                    Audience::City
                };
                let business_id = self
                    .businesses
                    .values()
                    .find(|b| b.owner == me && b.open && b.cash_minor >= 10000)
                    .map(|b| b.id);
                return Some((
                    reg.next_id(),
                    Found(Spec {
                        name: format!(
                            "{base} · {}",
                            person
                                .name
                                .split_whitespace()
                                .next()
                                .unwrap_or("Я")
                                .chars()
                                .take(30)
                                .collect::<String>()
                        ),
                        purpose: purpose.into(),
                        business_id,
                        rules: Rules {
                            audience,
                            capabilities: Set::from([f]),
                            lifetime_minutes: if f == Feature::ShortText {
                                Some(7 * 1440)
                            } else {
                                None
                            },
                        },
                    }),
                ));
            }
            if let Some(id) = existing {
                if !reg.apps[&id].members.contains(&me) && draw(18) < 70 {
                    return Some((id, Join));
                }
            } else {
                return Some((Id::from(me), Defer { need: f }));
            }
        }
        let mut choices = vec![];
        for (&id, a) in &reg.apps {
            if !a.built()
                || !matches!(a.status(self), Status::Prototype | Status::Live)
                || !a.joined(self, me)
            {
                continue;
            }
            if !a.team(self, me)
                && !a.spec.rules.capabilities.iter().any(|&f| eligible(f))
                && a.latest.contains_key(&me)
                && draw(32) < 50
            {
                return Some((id, Leave));
            }
            if draw(33) > 65 {
                continue;
            }
            if a.has(Feature::Booking) && !busy {
                let slots = a.slots(self, t, me);
                if let Some(s) = slots.iter().find(|s| {
                    s.host != me
                        && present(&self.residents[&s.host], t) == present(person, t)
                        && self.paths.get(&s.host).is_none_or(|p| p.booking.is_none())
                }) {
                    choices.push((id, Book { slot: s.slot }))
                } else if !slots.iter().any(|s| s.host == me) {
                    choices.push((
                        id,
                        Offer {
                            at_minute: (t.0 / DAY + 12) * DAY + 18 * 60,
                        },
                    ))
                }
            } else if a.has(Feature::Budget) {
                choices.push((
                    id,
                    Reserve {
                        reserve_minor: (person.wage_minor / 4).clamp(0, 1_000_000_000),
                    },
                ))
            } else if a.has(Feature::ShortText) {
                if let Some((&entry, _)) = a
                    .notes
                    .iter()
                    .rev()
                    .find(|(_, n)| n.author != me && a.readable(self, t.0, Some(me), n))
                    && draw(66) < 55
                {
                    choices.push((id, Read { entry }))
                } else {
                    choices.push((
                        id,
                        Write {
                            text: if person.traits.extraversion > 0.55 {
                                format!(
                                    "Завтра есть время на прогулку. Кто со мной? {}",
                                    t.plus_days(1).date_string()
                                )
                            } else if person.traits.openness > 0.55 {
                                format!(
                                    "Кого ещё интересует совместное занятие {}?",
                                    t.plus_days(3).date_string()
                                )
                            } else {
                                format!("Как у вас дела на неделе {}?", t.0 / DAY / 7 + 1)
                            },
                            parent_id: None,
                        },
                    ))
                }
            }
        }
        if choices.is_empty() {
            None
        } else {
            Some(choices.swap_remove(draw(62) as usize % choices.len()))
        }
    }
}
