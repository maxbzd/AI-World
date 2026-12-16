use super::*;
use crate::store::Store;
use anyhow::Context;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
enum Effect {
    Released(bool),
    Decided(Option<Answer>),
    Attended(Set<Person>),
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
enum Change {
    Enable(String),
    Fork(String),
    Disable,
    Accepted(Request),
    Trigger { ticket: Id, effect: Effect },
}
/// A private row in the normal event log. Not a DTO for viewers.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    version: u8,
    seq: Id,
    change: Change,
}
impl Record {
    fn event(seq: Id, change: Change) -> Event {
        Event::Community {
            record: Box::new(Self {
                seq,
                change,
                version: 1,
            }),
        }
    }
    pub(crate) fn check(&self, w: &World, t: Time, seq: i64) -> Result<()> {
        let s = &w.communities;
        ensure!(
            self.version == 1
                && seq > 0
                && self.seq == seq as Id
                && self.seq == s.revision + 1
                && self.seq < (1 << 53),
            "Номер события клуба"
        );
        let fresh = |scope: &str| {
            scope != s.scope && scope.len() == 32 && scope.bytes().all(|b| b.is_ascii_hexdigit())
        };
        let valid = match &self.change {
            Change::Enable(scope) => !s.enabled && fresh(scope),
            Change::Fork(scope) => !s.scope.is_empty() && fresh(scope),
            Change::Disable => s.enabled,
            Change::Accepted(r) => r.world_id == s.scope && r.validate(w, t).is_ok(),
            Change::Trigger { ticket, effect } => effect_at(w, t, *ticket).as_ref() == Some(effect),
        };
        ensure!(valid, "Не подтверждено событие клуба №{seq}");
        Ok(())
    }
}

fn effect_at(w: &World, t: Time, ticket: Id) -> Option<Effect> {
    let s = &w.communities;
    let (when, club, job) = s.due.get(&ticket)?;
    if !s.enabled || t != *when {
        return None;
    }
    let c = s.clubs.get(club)?;
    Some(match job {
        Job::Release(id) => {
            let d = c.drafts.get(id)?;
            Effect::Released(
                c.member(w, c.owner, t) && c.member(w, d.writer, t) && c.staff(d.writer),
            )
        }
        Job::Decide(id, p) => {
            let m = c.meetings.get(id)?;
            Effect::Decided(c.room(w, *p, t, m.voice).then(|| choose(w, c, m, *p)))
        }
        Job::Start(id) => {
            let m = c.meetings.get(id)?;
            let arrived = m
                .invited
                .iter()
                .copied()
                .filter(|&p| {
                    m.replies.get(&p) == Some(&Answer::Yes)
                        && c.room(w, p, t, m.voice)
                        && free(w, p, m.slot, Some(*id))
                        && w.residents[&p].body.health > 14.
                        && w.residents[&p].body.energy > 15.
                })
                .collect();
            Effect::Attended(arrived)
        }
    })
}

impl State {
    pub(crate) fn apply(
        &mut self,
        t: Time,
        rec: &Record,
        paths: &mut Paths,
        residents: &Map<Person, crate::world::Resident>,
    ) {
        // Fingerprint the gameplay, never the random per-file credential.
        // Reopening or forking without an action does not change the result.
        let bytes = match &rec.change {
            Change::Enable(_) => Some(vec![1]),
            Change::Fork(_) => None,
            Change::Disable => Some(vec![0]),
            Change::Accepted(r) => Some(
                serde_json::to_vec(&(t, r.actor, r.target, &r.action)).expect("community request"),
            ),
            Change::Trigger { .. } => {
                Some(serde_json::to_vec(&(t, &rec.change)).expect("calendar fact"))
            }
        };
        if let Some(bytes) = bytes {
            self.fingerprint = Some(crate::rng::mix(
                self.fingerprint.unwrap_or_default(),
                crate::rng::fnv1a(&bytes),
            ));
        }
        match &rec.change {
            Change::Enable(scope) => {
                self.scope = scope.clone();
                self.enabled = true;
            }
            Change::Fork(scope) => self.scope = scope.clone(),
            Change::Disable => {
                for club in self.clubs.values_mut() {
                    for d in club.drafts.values_mut() {
                        d.release = None;
                    }
                    for (&id, m) in &mut club.meetings {
                        if m.closed.is_none() {
                            m.close(paths, id, Outcome::Cancelled(rec.seq))
                        }
                    }
                }
                self.enabled = false;
                self.due.clear();
            }
            Change::Accepted(r) => self.execute(paths, residents, rec.seq, r),
            Change::Trigger { ticket, effect } => {
                let (_, id, job) = self.due.remove(ticket).unwrap();
                let c = self.clubs.get_mut(&id).unwrap();
                match (job, effect) {
                    (Job::Release(post), Effect::Released(ok)) => {
                        let d = c.drafts.get_mut(&post).unwrap();
                        d.release = None;
                        if *ok {
                            d.published = Some((t, rec.seq));
                        }
                    }
                    (Job::Decide(id, p), Effect::Decided(answer)) => {
                        if let Some(a) = answer {
                            c.meetings.get_mut(&id).unwrap().respond(paths, p, id, *a);
                        }
                    }
                    (Job::Start(id), Effect::Attended(here)) => c
                        .meetings
                        .get_mut(&id)
                        .unwrap()
                        .close(paths, id, Outcome::Started(rec.seq, here.clone())),
                    _ => unreachable!("validated community job"),
                }
            }
        }
    }
    pub(crate) fn audit(&self, t: Time) -> Result<()> {
        ensure!(
            self.due.values().all(|(due, ..)| *due > t),
            "Пропущено событие клуба"
        );
        Ok(())
    }
}

impl Store {
    pub(crate) fn community_copy(&self, out: &std::path::Path) -> Result<()> {
        // The source may advance after VACUUM INTO. Read the watermark from
        // the copy itself; never write a source revision into another save.
        if self.community_fork_point()?.is_none() {
            return Ok(());
        }
        let copy = Store::open(out)?;
        let Some((seq, t)) = copy.community_fork_point()? else {
            return Ok(());
        };
        let ev = Record::event(seq + 1, Change::Fork(copy.community_token()?));
        ensure!(
            copy.append(t, &ev)? as Id == seq + 1,
            "Изменился источник копии"
        );
        Ok(())
    }
}

impl Sim {
    /// Trusted owner decision, never triggered by opening a save or a projection.
    pub fn enable_communities(&mut self, on: bool) -> Result<()> {
        ensure!(
            self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "Завершите создание мира"
        );
        if self.world.communities.enabled == on {
            self.require_current()?;
            return Ok(());
        }
        let action = if on {
            Change::Enable(self.store.community_token()?)
        } else {
            Change::Disable
        };
        self.commit_community(action)?;
        Ok(())
    }
    pub(crate) fn require_current(&self) -> Result<()> {
        ensure!(
            self.store
                .community_current(self.world.communities.revision, self.world.now)?,
            "Откройте мир заново"
        );
        Ok(())
    }
    /// Compare the DB head and the clock *inside* the write transaction.
    /// A failed append never mutates the in-memory projection.
    fn commit_community(&mut self, change: Change) -> Result<()> {
        let seq = self.world.communities.revision + 1;
        let t = self.world.now;
        let ev = Record::event(seq, change);
        if let Event::Community { record } = &ev {
            record.check(&self.world, t, seq as i64)?;
        }
        self.store.begin()?;
        let commit = (|| -> Result<()> {
            self.require_current()?;
            ensure!(
                self.store.append(t, &ev)? as Id == seq,
                "Конфликт изменений"
            );
            self.store.commit()
        })();
        if let Err(err) = commit {
            self.store
                .rollback()
                .context("Ошибка отката, переоткройте мир")?;
            return Err(err);
        }
        self.world.apply(t, &ev);
        self.stats.events += 1;
        if let Some((when, ..)) = self.world.communities.due.get(&seq) {
            self.queue_community(seq, *when);
        }
        Ok(())
    }
    /// principal is supplied by the game, separately from the untrusted request.
    pub fn community_change(&mut self, principal: Person, r: Request) -> Result<Receipt> {
        self.require_current()?;
        let s = &self.world.communities;
        let deny = |reason| {
            Ok(Receipt {
                accepted: false,
                reason,
                event_refs: vec![],
                revision: s.revision,
                cost_minutes: 0,
                amount_minor: 0,
            })
        };
        if !s.enabled {
            return deny("off");
        }
        if r.actor != principal || r.world_id != s.scope {
            return deny(DENY);
        }
        let cost = r.action.cost();
        let yes = |seq| {
            Ok(Receipt {
                accepted: true,
                reason: "accepted",
                revision: seq,
                event_refs: vec![seq],
                cost_minutes: cost,
                amount_minor: 0,
            })
        };
        if let Some(&seq) = s.done.get(&r.request_id) {
            let prior = self.store.community_record(seq)?;
            return if matches!(prior, Event::Community{record} if record.change==Change::Accepted(r))
            {
                yes(seq)
            } else {
                deny("request_conflict")
            };
        }
        if s.revision != r.expected_revision || self.world.now != r.now_minute {
            return deny(STALE);
        }
        if let Err(reason) = r.validate(&self.world, self.world.now) {
            return deny(reason);
        }
        self.commit_community(Change::Accepted(r))?;
        yes(self.world.communities.revision)
    }
    /// Called inside the scheduler's normal transaction; no second clock.
    pub(crate) fn community_tick(&mut self, t: Time, ticket: Id) -> Result<()> {
        if let Some(effect) = effect_at(&self.world, t, ticket) {
            let seq = self.world.communities.revision + 1;
            let ev = Record::event(seq, Change::Trigger { ticket, effect });
            ensure!(
                self.store.append(t, &ev)? as Id == seq,
                "Конфликт задач клуба"
            );
            self.world.apply(t, &ev);
            self.stats.events += 1;
        }
        Ok(())
    }
}
