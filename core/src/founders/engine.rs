use super::*;
use crate::{
    judge::Judge,
    life::{Booking, Change},
    model::{ResolvedAction, Stat},
};
use Command::*;
pub(super) struct Prepared {
    pub record: Record,
    pub appointment: Option<Booking>,
    next: Option<App>,
    effects: Vec<(Rid, Delta)>,
}

fn text(s: &str, n: usize) -> bool {
    !s.is_empty() && s.trim() == s && s.chars().count() <= n && !s.chars().any(|c| c.is_control())
}
pub(super) fn valid_key(s: &str) -> bool {
    (1..=96).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_.:".contains(&b))
}
fn rules(r: &Rules) -> Result<()> {
    ensure!(!r.capabilities.is_empty(), "empty capabilities");
    if let Some(ttl) = r.lifetime_minutes {
        ensure!(
            r.capabilities.contains(&Feature::ShortText) && (60..=43200).contains(&ttl),
            "invalid lifetime"
        )
    }
    Ok(())
}

impl World {
    pub(super) fn prepare_product(&self, t: SimTime, me: Rid, q: &Request) -> Result<Prepared> {
        let reg = &self.founders;
        ensure!(available(self, me, t), "resident unavailable");
        ensure!(
            valid_key(&q.world_id) && valid_key(&q.request_id) && q.actor_account_id.is_none(),
            "invalid request or account"
        );
        ensure!(
            reg.world_id.as_ref().is_none_or(|x| x == &q.world_id),
            "different world"
        );
        ensure!(
            q.expected_revision == reg.revision && reg.revision < MAX,
            "stale revision"
        );
        ensure!(!reg.used.contains_key(&q.request_id), "duplicate");
        let r = &self.residents[&me];
        let rev = reg.revision + 1;
        let id = q.target_id;
        let mut effects = Vec::new();
        let mut appointment = None;
        let next;
        let mut observations = vec![];
        let mut alternatives = vec![];
        let (cost_minutes, amount_minor, business) = match &q.command {
            Defer { need } => {
                next = None;
                ensure!(
                    q.target_kind == "resident" && id == Id::from(me),
                    "wrong subject"
                );
                observations = reg.evidence(me, *need, t.0);
                ensure!(observations.len() >= 2, "no repeat");
                alternatives = self.other_apps(me, *need);
                (5, 0, None)
            }
            Found(s) => {
                ensure!(
                    q.target_kind == "app" && id == reg.next_id() && id <= MAX,
                    "app id unavailable"
                );
                ensure!(
                    text(&s.name, 60) && text(&s.purpose, 200),
                    "name or purpose"
                );
                rules(&s.rules)?;
                ensure!(r.works.iter().all(|w| w.id < u32::MAX), "work limit");
                let mut start = ResolvedAction::new(Primitive::CreateWork {
                    work: "app".into(),
                    title: s.name.clone(),
                });
                // This is the same judge and life enrichment used by R6, not an inserted fake Work.
                if let Primitive::CreateWork { work, title } = start.primitive.clone() {
                    Judge::create_work(r, r.age(t), &work, &title, &mut start);
                }
                ensure!(start.ok, "{}", start.note);
                life::enrich(self, r, t, &mut start);
                let work = start
                    .effects
                    .iter()
                    .find_map(|(_, d)| match d {
                        Delta::StartWork { work } => Some(work.id),
                        _ => None,
                    })
                    .ok_or_else(|| anyhow::anyhow!("work not created"))?;
                effects.extend(start.effects);
                let mut a = App {
                    spec: s.clone(),
                    founder: me,
                    work,
                    manager: me,
                    city: r.city.clone(),
                    since: t.0,
                    stage: Status::Prototype,
                    editions: vec![],
                    invites: Map::new(),
                    members: Set::new(),
                    partners: Set::new(),
                    blocked: Set::new(),
                    declined: Set::new(),
                    successor: None,
                    units: 0,
                    tested: Map::new(),
                    readers: Map::new(),
                    latest: Map::new(),
                    seen: Map::new(),
                    notes: Map::new(),
                    slots: Map::new(),
                    balances: Map::new(),
                };
                a.members.insert(me);
                next = Some(a);
                for &f in &s.rules.capabilities {
                    observations.extend(reg.evidence(me, f, t.0));
                    alternatives.extend(self.other_apps(me, f));
                }
                alternatives.sort();
                alternatives.dedup();
                (
                    start.minutes as u32,
                    2500 * s.rules.capabilities.len() as i64,
                    s.business_id,
                )
            }
            cmd => {
                ensure!(q.target_kind == "app", "target mismatch");
                let Some(existing) = reg.apps.get(&id) else {
                    bail!("unknown app")
                };
                let mut a = existing.clone();
                let status = a.status(self);
                let admin = a.owner(self) == Some(me);
                let team = a.team(self, me);
                let member = a.joined(self, me);
                let active = matches!(status, Status::Live | Status::Prototype);
                ensure!(status != Status::Closed || matches!(cmd, Leave), "closed");
                if cmd.usage() {
                    ensure!(active && member && a.built(), "not active member")
                }
                let (cost, amount) = match cmd {
                    Invite { resident, team } => {
                        ensure!(
                            admin
                                && active
                                && *resident != me
                                && available(self, *resident, t)
                                && !a.members.contains(resident)
                                && !a.invites.contains_key(resident)
                                && !a.blocked.contains(resident)
                                && !a.declined.contains(resident),
                            "invitation denied"
                        );
                        a.invites.insert(*resident, *team);
                        (10, 0)
                    }
                    Join => {
                        ensure!(
                            active && a.admits(self, me) && !a.members.contains(&me),
                            "membership denied"
                        );
                        if a.invites.remove(&me) == Some(true) {
                            a.partners.insert(me);
                        }
                        a.members.insert(me);
                        a.declined.remove(&me);
                        (5, 0)
                    }
                    Decline => {
                        ensure!(a.invites.remove(&me).is_some(), "not invited");
                        a.declined.insert(me);
                        (1, 0)
                    }
                    Leave | Revoke { .. } => {
                        let who = if let Revoke { resident } = cmd {
                            ensure!(
                                admin
                                    && *resident != me
                                    && available(self, *resident, t)
                                    && !a.blocked.contains(resident),
                                "revocation denied"
                            );
                            a.blocked.insert(*resident);
                            *resident
                        } else {
                            ensure!(!admin && a.members.contains(&me), "cannot leave");
                            me
                        };
                        if a.successor == Some(who) {
                            a.successor = None;
                        }
                        a.members.remove(&who);
                        a.declined.insert(who);
                        a.invites.remove(&who);
                        a.partners.remove(&who);
                        a.slots.retain(|_, s| s.host != who);
                        a.balances.remove(&who);
                        a.tested.remove(&who);
                        for ids in a.readers.values_mut() {
                            ids.remove(&who);
                        }
                        a.latest.remove(&who);
                        a.seen.remove(&who);
                        (2, 0)
                    }
                    Contribute => {
                        ensure!(
                            team && status == Status::Prototype && a.units < 12,
                            "no contribution"
                        );
                        let skill = life::effective(self, r, "coding", t);
                        a.units += if skill >= 50. { 2 } else { 1 };
                        effects
                            .push((me, life::experience(self, r, t, "coding", "experience", 60)));
                        (60, 0)
                    }
                    Release => {
                        let ready = self.residents[&a.founder].works.iter().any(|w| {
                            w.id == a.work && w.kind == "app" && w.published.is_some_and(|p| p <= t)
                        });
                        ensure!(
                            admin && status == Status::Prototype && ready,
                            "work not ready"
                        );
                        ensure!(
                            a.units >= 2 * a.spec.rules.capabilities.len() as u32,
                            "not built"
                        );
                        ensure!(a.pilot_passed(self, t), "no independent pilot");
                        a.stage = Status::Live;
                        a.editions.push(Edition {
                            version: 1,
                            at_minute: t.0,
                            rules: a.spec.rules.clone(),
                        });
                        (45, 1000)
                    }
                    Update(new) => {
                        rules(new)?;
                        ensure!(
                            admin
                                && status == Status::Live
                                && new != &a.spec.rules
                                && a.editions.len() < 256,
                            "no change"
                        );
                        // A new primitive requires a separate implementation, not a string.
                        ensure!(
                            new.capabilities.is_subset(&a.spec.rules.capabilities),
                            "cannot ship untested features"
                        );
                        if !new.capabilities.contains(&Feature::Booking) {
                            a.slots.clear()
                        }
                        if !new.capabilities.contains(&Feature::Budget) {
                            a.balances.clear()
                        }
                        if a.spec.rules.audience != new.audience {
                            // Revoked access must not linger through an old link. Team consent
                            // does not automatically invite every old reader into a private club.
                            if new.audience == Audience::Invite {
                                a.members.retain(|id| *id == me || a.partners.contains(id));
                            }
                            a.slots.clear();
                        }
                        a.spec.rules = new.clone();
                        a.editions.push(Edition {
                            version: a.editions.len() as u32 + 1,
                            at_minute: t.0,
                            rules: new.clone(),
                        });
                        (60, 500)
                    }
                    Pause => {
                        ensure!(admin && status == Status::Live, "not live");
                        a.stage = Status::Paused;
                        a.slots.clear();
                        (5, 0)
                    }
                    Resume => {
                        ensure!(admin && status == Status::Paused, "not paused");
                        a.stage = Status::Live;
                        (10, 0)
                    }
                    Close => {
                        ensure!(admin, "not owner");
                        a.stage = Status::Closed;
                        a.slots.clear();
                        a.balances.clear();
                        a.invites.clear();
                        a.successor = None;
                        (10, 0)
                    }
                    Transfer { resident } => {
                        ensure!(
                            admin
                                && a.spec.business_id.is_none()
                                && status == Status::Live
                                && *resident != me
                                && a.joined(self, *resident)
                                && available(self, *resident, t),
                            "transfer denied"
                        );
                        a.successor = Some(*resident);
                        (10, 0)
                    }
                    AcceptOwnership => {
                        ensure!(
                            a.successor == Some(me)
                                && member
                                && status == Status::Live
                                && a.spec.business_id.is_none(),
                            "not proposed"
                        );
                        a.successor = None;
                        a.manager = me;
                        a.partners.remove(&me);
                        (10, 0)
                    }
                    Write {
                        text: body,
                        parent_id,
                    } => {
                        ensure!(a.has(Feature::ShortText) && text(body, 280), "invalid post");
                        if let Some(p) = parent_id {
                            ensure!(
                                a.notes
                                    .get(p)
                                    .is_some_and(|n| a.readable(self, t.0, Some(me), n)),
                                "no source"
                            )
                        }
                        let public = status == Status::Live
                            && a.spec.rules.audience == Audience::Public
                            && parent_id.is_none_or(|p| a.notes[&p].visibility == "public");
                        let expires_minute =
                            a.spec.rules.lifetime_minutes.map(|m| t.0 + i64::from(m));
                        if !public {
                            let mut cohort = a.members.clone();
                            if let Some(owner) = a.owner(self) {
                                cohort.insert(owner);
                            }
                            cohort.retain(|&id| a.joined(self, id));
                            a.readers.insert(rev, cohort);
                        }
                        a.notes.insert(
                            rev,
                            Note {
                                entry: rev,
                                author: me,
                                created_minute: t.0,
                                text: body.clone(),
                                parent_id: *parent_id,
                                expires_minute,
                                visibility: if public { "public" } else { "group" },
                            },
                        );
                        (8, 0)
                    }
                    Read { entry } => {
                        ensure!(
                            a.notes.get(entry).is_some_and(
                                |n| n.author != me && a.readable(self, t.0, Some(me), n)
                            ),
                            "unreadable"
                        );
                        a.seen.insert(me, *entry);
                        (4, 0)
                    }
                    Offer { at_minute } => {
                        ensure!(
                            a.has(Feature::Booking)
                                && *at_minute >= t.0 + 60
                                && *at_minute <= t.0 + 14 * DAY,
                            "bad slot"
                        );
                        a.slots.retain(|_, s| s.at_minute > t.0);
                        ensure!(
                            !a.slots.values().any(|s| s.host == me)
                                && self.paths.get(&me).is_none_or(|p| p.booking.is_none()),
                            "busy"
                        );
                        a.slots.insert(
                            rev,
                            Slot {
                                slot: rev,
                                host: me,
                                at_minute: *at_minute,
                            },
                        );
                        (10, 0)
                    }
                    Book { slot } => {
                        let Some(s) = a.slots(self, t, me).into_iter().find(|s| s.slot == *slot)
                        else {
                            bail!("slot unavailable")
                        };
                        let host = s.host;
                        ensure!(
                            host != me
                                && present(r, t) == present(&self.residents[&host], t)
                                && [me, host].iter().all(|id| self
                                    .paths
                                    .get(id)
                                    .is_none_or(|p| p.booking.is_none())),
                            "calendar conflict"
                        );
                        a.slots.remove(slot);
                        let b = Booking {
                            host,
                            guest: me,
                            when: SimTime(s.at_minute),
                            place: "совместное занятие".into(),
                        };
                        for (actor, other) in [(me, host), (host, me)] {
                            effects.push((
                                actor,
                                life::delta(Change::Calendar {
                                    booking: Some(b.clone()),
                                    other,
                                    note: "Согласовано занятие".into(),
                                    attended: false,
                                    failed: false,
                                }),
                            ));
                        }
                        appointment = Some(b);
                        (5, 0)
                    }
                    Reserve { reserve_minor } => {
                        ensure!(
                            a.has(Feature::Budget) && (0..=1_000_000_000).contains(reserve_minor),
                            "invalid budget"
                        );
                        let free_minor = r
                            .cash_minor
                            .checked_sub(*reserve_minor)
                            .ok_or_else(|| anyhow::anyhow!("overflow"))?;
                        a.balances.insert(
                            me,
                            Balance {
                                reserve_minor: *reserve_minor,
                                free_minor,
                                at_minute: t.0,
                            },
                        );
                        (3, 0)
                    }
                    _ => unreachable!(),
                };
                if cmd.usage() && !team && me != a.founder {
                    if status == Status::Prototype {
                        a.tested
                            .entry(me)
                            .or_default()
                            .insert(cmd.feature().unwrap());
                    }
                    a.latest.insert(me, t.0);
                }
                let biz = a.spec.business_id;
                next = Some(a);
                (cost, amount, biz)
            }
        };
        let (_, used) = reg
            .costs
            .get(&me)
            .copied()
            .filter(|(day, _)| *day == t.0 / DAY)
            .unwrap_or_default();
        ensure!(cost_minutes + used <= 360, "daily limit");
        if amount_minor > 0 {
            if let Some(id) = business {
                ensure!(
                    self.businesses
                        .get(&id)
                        .is_some_and(|b| b.open && b.owner == me && b.cash_minor >= amount_minor),
                    "business not available"
                );
                effects.push((
                    me,
                    Delta::BusinessCash {
                        id,
                        amount: -amount_minor,
                    },
                ))
            } else {
                ensure!(r.cash_minor >= amount_minor, "not enough cash");
                effects.push((
                    me,
                    Delta::Cash {
                        amount: -amount_minor,
                    },
                ))
            }
        }
        effects.push((
            me,
            Delta::Stat {
                stat: Stat::Energy,
                d: -(cost_minutes as f32) / 30.,
            },
        ));
        let record = Record {
            request: q.clone(),
            actor: me,
            cost_minutes,
            amount_minor,
            observations,
            alternatives,
        };
        Ok(Prepared {
            record,
            appointment,
            next,
            effects,
        })
    }
    pub(super) fn other_apps(&self, me: Rid, need: Feature) -> Vec<Id> {
        self.founders
            .apps
            .iter()
            .filter(|(_, a)| {
                a.has(need)
                    && matches!(a.status(self), Status::Live | Status::Prototype)
                    && a.built()
                    && a.admits(self, me)
            })
            .map(|(&id, _)| id)
            .collect()
    }
}
pub(crate) fn validate(w: &World, t: SimTime, ev: &Event) -> Result<()> {
    match ev {
        Event::Product85 { record } => ensure!(
            w.prepare_product(t, record.actor, &record.request)?.record == **record,
            "invalid product receipt"
        ),
        Event::WorkMonthly {
            id,
            work,
            income_minor,
            ..
        } if *income_minor != 0 => ensure!(!w.founders.managed(*id, *work), "duplicate app income"),
        _ => {}
    }
    Ok(())
}
pub(crate) fn fold(w: &mut World, t: SimTime, ev: &Event) -> bool {
    if let Event::Product85 { record } = ev {
        let Ok(p) = w.prepare_product(t, record.actor, &record.request) else {
            return false;
        };
        if p.record != **record {
            return false;
        }
        for (id, d) in p.effects {
            w.apply_delta(t, id, &d)
        }
        let reg = &mut w.founders;
        let me = record.actor;
        reg.world_id
            .get_or_insert_with(|| record.request.world_id.clone());
        let q = &record.request;
        reg.used.insert(q.request_id.clone(), reg.revision + 1);
        let value = reg.costs.entry(me).or_default();
        if value.0 != t.0 / DAY {
            *value = (t.0 / DAY, 0)
        }
        value.1 += record.cost_minutes;
        if let Defer { need } = q.command {
            reg.deferred.insert((me, need), t.0);
        }
        if let Some(a) = p.next {
            reg.linked.insert((a.founder, a.work));
            reg.apps.insert(q.target_id, a);
        }
    } else if validate(w, t, ev).is_err() {
        return false;
    }
    w.founders.revision += 1;
    let shortfall = match ev {
        Event::LivingCosts {
            id, amount_minor, ..
        } => w
            .residents
            .get(id)
            .is_some_and(|r| r.cash_minor < *amount_minor),
        _ => false,
    };
    w.founders.observe(t.0, ev, shortfall);
    true
}
