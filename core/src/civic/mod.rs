//! Opt-in local municipal desk. The ordinary world event stream is the sole writer.
//! A receipt is never evidence of attendance. Times are simulation minutes.
use crate::{events::Event, sim::Sim, time::SimTime, world::World};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;

const BUDGET: i64 = 10_000;
const GRANT: i64 = 7_500;
pub const VISIT: i64 = 30;
const WAIT: usize = 1;
const MAX_EVENTS: usize = 50_000;

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    ToolLibrary,
    RepairDesk,
}
pub const SERVICES: [Service; 2] = [Service::ToolLibrary, Service::RepairDesk];
#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Channel {
    Portal,
    InPerson,
}
#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Comment {
    MoreHours,
    AccessibleVenue,
    KeepBudget,
}
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Apply { slot: i64, channel: Channel },
    Cancel { ticket: i64 },
    Attend { ticket: i64 },
    Propose,
    Discuss { point: Comment },
    Fund,
}
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world_id: String,
    pub request_id: String,
    pub actor: u32,
    pub expected_revision: i64,
    pub expected_minute: i64,
    pub service: Service,
    pub action: Action,
}
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub seq: i64,
    pub request: Request,
    pub effect: Effect,
}
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Effect {
    Application,
    Queued,
    Existing(i64),
    Cancelled,
    Attended,
    Published,
    Discussed,
    Funded,
}
#[derive(Clone, Debug, Serialize)]
struct Ticket {
    actor: u32,
    service: Service,
    slot: i64,
    channel: Channel,
    cancelled: bool,
    attended_at: Option<i64>,
}
#[derive(Clone, Debug, Default, Serialize)]
struct Project {
    proposal: Option<(i64, u32)>,
    comments: BTreeMap<u32, Comment>,
    decision: Option<i64>,
}
#[derive(Clone, Debug, Default, Serialize)]
pub struct Civic {
    #[serde(skip)]
    seen_db: std::cell::Cell<Option<i64>>,
    receipts: BTreeMap<String, Record>,
    tickets: BTreeMap<i64, Ticket>,
    projects: BTreeMap<Service, Project>,
    // Derived, bounded indexes. Never serialize tuple keys as JSON map keys.
    #[serde(skip)]
    by_slot: BTreeMap<(Service, i64), Vec<i64>>,
    #[serde(skip)]
    by_actor: BTreeMap<u32, Vec<i64>>,
}
fn fail(msg: &str) -> anyhow::Error {
    anyhow::anyhow!("{msg}")
}
pub fn slots(now: i64) -> Vec<i64> {
    let day = now.div_euclid(1440) * 1440;
    (0..=7)
        .flat_map(|d| [day + d * 1440 + 1080, day + d * 1440 + 1200])
        .filter(|t| *t > now && *t <= now + 7 * 1440)
        .collect()
}
impl Civic {
    pub fn is_empty(&self) -> bool {
        self.receipts.is_empty()
    }
    fn capacity(&self, s: Service) -> usize {
        1 + usize::from(self.projects.get(&s).is_some_and(|p| p.decision.is_some()))
    }
    fn budget(&self) -> i64 {
        BUDGET
            - GRANT
                * self
                    .projects
                    .values()
                    .filter(|p| p.decision.is_some())
                    .count() as i64
    }
    fn line(&self, s: Service, slot: i64) -> impl Iterator<Item = i64> + '_ {
        self.by_slot
            .get(&(s, slot))
            .into_iter()
            .flatten()
            .copied()
            .filter(|i| !self.tickets[i].cancelled)
    }
    fn confirmed(&self, id: i64, t: &Ticket) -> bool {
        self.line(t.service, t.slot)
            .take(self.capacity(t.service))
            .any(|n| n == id)
    }
    fn status(&self, id: i64, t: &Ticket, now: i64) -> &'static str {
        if t.cancelled {
            "cancelled"
        } else if let Some(started) = t.attended_at {
            if now < started + VISIT {
                "in_service"
            } else {
                "attended"
            }
        } else if now > t.slot {
            "expired"
        } else if self.confirmed(id, t) {
            "booked"
        } else {
            "waiting"
        }
    }
    pub fn overlaps(&self, actor: u32, start: i64, minutes: i64) -> bool {
        self.by_actor.get(&actor).into_iter().flatten().any(|id| {
            let t = &self.tickets[id];
            !t.cancelled && t.slot < start.saturating_add(minutes) && start < t.attended_at.unwrap_or(t.slot) + VISIT
        })
    }
    fn receipt(&self, q: &Request) -> Result<Option<&Record>> {
        if let Some(r) = self.receipts.get(&q.request_id) {
            ensure!(r.request == *q, "Ключ уже использован для другой команды");
            Ok(Some(r))
        } else {
            Ok(None)
        }
    }
    pub fn fold(&mut self, r: &Record) {
        let q = &r.request;
        let id = r.seq;
        match (&q.action, &r.effect) {
            (Action::Apply { slot, channel }, Effect::Application | Effect::Queued) => {
                self.tickets.insert(
                    id,
                    Ticket {
                        actor: q.actor,
                        service: q.service,
                        slot: *slot,
                        channel: *channel,
                        cancelled: false,
                        attended_at: None,
                    },
                );
                self.by_slot.entry((q.service, *slot)).or_default().push(id);
                self.by_actor.entry(q.actor).or_default().push(id);
            }
            (Action::Cancel { ticket }, Effect::Cancelled) => {
                if let Some(t) = self.tickets.get_mut(ticket) {
                    t.cancelled = true;
                }
            }
            (Action::Attend { ticket }, Effect::Attended) => {
                if let Some(t) = self.tickets.get_mut(ticket) {
                    t.attended_at = Some(q.expected_minute);
                }
            }
            (Action::Propose, Effect::Published) => {
                self.projects.entry(q.service).or_default().proposal = Some((id, q.actor))
            }
            (Action::Discuss { point }, Effect::Discussed) => {
                self.projects
                    .entry(q.service)
                    .or_default()
                    .comments
                    .insert(q.actor, *point);
            }
            (Action::Fund, Effect::Funded) => {
                self.projects.entry(q.service).or_default().decision = Some(id)
            }
            _ => {}
        }
        self.receipts.insert(q.request_id.clone(), r.clone());
    }
}
fn eligible(w: &World, actor: u32) -> bool {
    w.residents
        .get(&actor)
        .is_some_and(|r| r.alive && !r.real && r.city == w.home_city_name)
}
fn validate(w: &World, q: &Request, at: i64, historical: bool) -> Result<Effect> {
    let c = &w.civic;
    ensure!(
        !q.world_id.is_empty() && q.world_id.len() <= 128,
        "Нет идентификатора мира"
    );
    ensure!(
        (8..=96).contains(&q.request_id.len())
            && q.request_id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_:.".contains(&b)),
        "Неверный ключ запроса"
    );
    ensure!(
        c.receipts.len() < MAX_EVENTS
            || matches!(q.action, Action::Cancel { .. } | Action::Attend { .. }),
        "Лимит новых обращений в этом мире"
    );
    ensure!(q.expected_minute == at, "Время мира изменилось");
    let p = c.projects.get(&q.service);
    if !matches!(q.action, Action::Fund | Action::Cancel { .. }) {
        ensure!(eligible(w, q.actor), "Нужен местный вымышленный житель");
    }
    Ok(match q.action {
        Action::Apply { slot, .. } => {
            ensure!(
                slots(at).contains(&slot),
                "Приём доступен только в одном из предложенных интервалов"
            );
            let line = c.line(q.service, slot).collect::<Vec<_>>();
            if let Some(id) = line.iter().find(|id| c.tickets[id].actor == q.actor) {
                return Ok(Effect::Existing(*id));
            }
            ensure!(
                line.len() < c.capacity(q.service) + WAIT,
                "Места и очередь ожидания заполнены"
            );
            ensure!(
                !c.by_actor
                    .get(&q.actor)
                    .into_iter()
                    .flatten()
                    .map(|id| &c.tickets[id])
                    .any(|t| !t.cancelled && t.slot == slot),
                "Житель уже записан на это время"
            );
            ensure!(
                !w.paths
                    .get(&q.actor)
                    .and_then(|p| p.booking.as_ref())
                    .is_some_and(|b| b.when.0 < slot + VISIT && slot < b.when.0 + 90),
                "Время занято встречей"
            );
            if line.len() < c.capacity(q.service) {
                Effect::Application
            } else {
                Effect::Queued
            }
        }
        Action::Cancel { ticket } | Action::Attend { ticket } => {
            let t = c
                .tickets
                .get(&ticket)
                .filter(|t| {
                    t.actor == q.actor && t.service == q.service && !t.cancelled && t.attended_at.is_none()
                })
                .ok_or_else(|| fail("Активная личная заявка не найдена"))?;
            if matches!(q.action, Action::Cancel { .. }) {
                ensure!(at < t.slot, "Время отмены прошло");
                Effect::Cancelled
            } else {
                ensure!(
                    // Old prototype receipts could start late. Replay preserves their actual start;
                    // new sessions cannot overrun the institution's staffed interval.
                    (at == t.slot || (historical && at > t.slot && at < t.slot + VISIT))
                        && c.confirmed(ticket, t),
                    "Нет подтверждённой записи в текущее время: приём начинается в назначенную минуту"
                );
                Effect::Attended
            }
        }
        Action::Propose => {
            ensure!(
                p.and_then(|p| p.proposal).is_none(),
                "Проект уже опубликован"
            );
            Effect::Published
        }
        Action::Discuss { .. } => {
            let p = p
                .filter(|p| p.proposal.is_some() && p.decision.is_none())
                .ok_or_else(|| fail("Нет открытого обсуждения"))?;
            ensure!(!p.comments.contains_key(&q.actor), "Мнение уже учтено");
            Effect::Discussed
        }
        Action::Fund => {
            ensure!(q.actor == 0, "Решение принимает учреждение");
            let p = p
                .filter(|p| p.proposal.is_some() && p.decision.is_none())
                .ok_or_else(|| fail("Нет открытого проекта"))?;
            ensure!(
                p.comments
                    .keys()
                    .any(|id| Some(*id) != p.proposal.map(|(_, a)| a)),
                "Нужно мнение другого жителя"
            );
            ensure!(c.budget() >= GRANT, "Городскому бюджету не хватает средств");
            Effect::Funded
        }
    })
}
pub fn validate_record(w: &World, r: &Record, seq: i64, at: i64) -> Result<()> {
    ensure!(
        r.seq == seq
            && seq.checked_sub(1) == Some(r.request.expected_revision)
            && w.civic.receipt(&r.request)?.is_none(),
        "Повтор или нарушенная ссылка в журнале портала"
    );
    ensure!(
        validate(w, &r.request, at, true)? == r.effect,
        "Эффект не соответствует состоянию города"
    );
    Ok(())
}
fn reply(r: &Record, replayed: bool) -> Value {
    json!({"accepted":true,"replayed":replayed,"revision":r.seq,"event_refs":[r.seq],"effect":r.effect,"ticket":match r.effect{Effect::Application|Effect::Queued=>Some(r.seq),Effect::Existing(t)=>Some(t),_=>None},
      "assigned_minor":if r.effect==Effect::Funded{GRANT}else{0},"reserved_minutes":if matches!(r.effect,Effect::Application|Effect::Queued){VISIT}else{0}})
}
impl Sim {
    /// World/receipt provenance is checked on first use and after any out-of-connection write.
    /// The check is read-only and fails closed; a stale player must reopen the save.
    fn civic_checked_head(&self) -> Result<i64> {
        let version = self.store.civic_data_version()?;
        if self.world.civic.seen_db.get() != Some(version) {
            self.store.civic_check_index()?;
            let mut mirror = World::default();
            let mut replay = self.store.saved_replay()?;
            self.store
                .visit_events(|seq, at, ev| replay.apply(&mut mirror, seq, at, &ev))?;
            replay.finish(&mut mirror)?;
            ensure!(
                mirror.digest() == self.world.digest()
                    && mirror.now == self.world.now
                    && version == self.store.civic_data_version()?,
                "Сохранение изменилось в другом процессе; откройте мир заново"
            );
            self.world.civic.seen_db.set(Some(version));
        }
        self.store.civic_head()
    }
    /// Check an absolute destination, not a relative time jump. Never changes the world itself.
    pub fn civic_arrival_target(
        &self,
        host: &str,
        world: &str,
        actor: u32,
        ticket: i64,
        rev: i64,
        minute: i64,
    ) -> Result<i64> {
        ensure!(host == world, "Открыт другой мир");
        let head = self.civic_checked_head()?;
        let t = self
            .world
            .civic
            .tickets
            .get(&ticket)
            .filter(|t| {
                t.actor == actor
                    && !t.cancelled
                    && t.attended_at.is_none()
                    && self.world.civic.confirmed(ticket, t)
            })
            .ok_or_else(|| fail("Нет личной подтверждённой записи"))?;
        ensure!(
            eligible(&self.world, actor),
            "Нужен местный вымышленный житель"
        );
        if self.world.now.0 == t.slot {
            return Ok(t.slot);
        }
        ensure!(
            head == rev && minute == self.world.now.0,
            "Условия изменились"
        );
        ensure!(
            self.world.now.0 < t.slot && slots(self.world.now.0).contains(&t.slot),
            "Интервал для перехода прошёл"
        );
        Ok(t.slot)
    }
    pub fn civic_command(&mut self, host: &str, q: Request) -> Result<Value> {
        ensure!(host == q.world_id, "Открыт другой мир");
        ensure!(
            self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "Сначала подтвердите состав жителей"
        );
        let head = self.civic_checked_head()?;
        if let Some(r) = self.world.civic.receipt(&q)? {
            return Ok(reply(r, true));
        }
        ensure!(
            q.expected_revision == head,
            "Журнал изменился: обновите условия"
        );
        let effect = validate(&self.world, &q, self.world.now.0, false)?;
        let r = Record {
            seq: head.checked_add(1).ok_or_else(|| fail("Журнал заполнен"))?,
            request: q,
            effect,
        };
        let ev = Event::Civic {
            record: Box::new(r.clone()),
        };
        self.store.civic_append(head, self.world.now, &ev)?;
        self.world.apply(self.world.now, &ev);
        Ok(reply(&r, false))
    }
    pub fn civic_view(&self, host: &str, actor: Option<u32>) -> Result<Value> {
        let w = &self.world;
        let c = &w.civic;
        let at = w.now.0;
        let services=SERVICES.iter().map(|&s|{
            let p=c.projects.get(&s);
            json!({"service":s,"capacity":c.capacity(s),"project":p.and_then(|p|p.proposal.map(|x|x.0)),"decision":p.and_then(|p|p.decision),"discussion":p.map(|p|p.comments.values().collect::<Vec<_>>()).unwrap_or_default(),
            "slots":slots(at).iter().map(|t|{let n=c.line(s,*t).count();json!({"minute":t,"date":SimTime(*t).date_string(),"free":c.capacity(s).saturating_sub(n),"waiting":n.saturating_sub(c.capacity(s))})}).collect::<Vec<_>>()})
        }).collect::<Vec<_>>();
        let desk=actor.map(|a|c.by_actor.get(&a).into_iter().flatten().rev().take(64).map(|i|{
            let t=&c.tickets[i];json!({"ticket":i,"service":t.service,"slot":t.slot,"date":SimTime(t.slot).date_string(),"status":c.status(*i,t,at),"channel":t.channel})
        }).collect::<Vec<_>>());
        Ok(
            json!({"world_id":host,"revision":self.civic_checked_head()?,"now_minute":at,"budget_minor":c.budget(),"cost_minor":GRANT,
          "duration_minutes":VISIT,"services":services,"desk":desk,"actors":w.residents.values().filter(|r|eligible(w,r.id)).map(|r|json!({"id":r.id,"name":r.name})).collect::<Vec<_>>() }),
        )
    }
}
