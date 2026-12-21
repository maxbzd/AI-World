//! Optional, local-only shared calendar. Invitation, RSVP, joining and elapsed participation are independent facts.
mod model;
use crate::{
    events::Event,
    model::{Activity, Delta, Primitive, ResolvedAction, Stat},
    replay::SavedReplay,
    rng::fnv1a,
    store::Store,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, ensure};
pub use model::{Answer, Op, Service};
use model::{Calendar, work};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{collections::BTreeMap, path::Path};

#[derive(Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Input {
    View {
        actor: u32,
    },
    Act {
        actor: u32,
        world_id: String,
        expected_revision: i64,
        expected_now: i64,
        request_id: String,
        op: Op,
    },
}
pub fn writable(i: &Input) -> bool {
    matches!(i, Input::Act { .. })
}
const MARK: &str = "Изменены личные планы · №120";
const TABLES:&str="CREATE TABLE IF NOT EXISTS calendar120_state(id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calendar120_requests(scope TEXT NOT NULL,request TEXT NOT NULL,actor INTEGER NOT NULL,op TEXT NOT NULL,seq INTEGER NOT NULL,PRIMARY KEY(scope,request));";
fn load(c: &Connection) -> Result<Option<Calendar>> {
    let table: bool=c.query_row("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='calendar120_state')",[],|r|r.get(0))?;
    let latest: Option<i64> = c.query_row(
        "SELECT MAX(seq) FROM events WHERE kind='god' AND json_extract(payload,'$.note')=?",
        [MARK],
        |r| r.get(0),
    )?;
    if !table {
        ensure!(latest.is_none(), "Утеряно закрытое состояние календаря");
        return Ok(None);
    }
    let data: Option<String> = c
        .query_row("SELECT data FROM calendar120_state WHERE id=1", [], |r| {
            r.get(0)
        })
        .optional()?;
    let Some(raw) = data else {
        ensure!(latest.is_none(), "Утеряна закрытая запись календаря");
        return Ok(None);
    };
    let state: Calendar = serde_json::from_str(&raw).context("Испорчено состояние календаря")?;
    ensure!(
        latest == Some(state.seq),
        "Закрытое состояние отстаёт от журнала"
    );
    let limit = SimTime::from_ymd(9999, 12, 31).0;
    ensure!(
        state.rooms.len() <= 4096
            && state
                .zones
                .values()
                .all(|z| (-720..=840).contains(z) && z % 15 == 0),
        "Испорчены параметры календаря"
    );
    for (&id, m) in &state.rooms {
        ensure!(
            id > 0
                && id == m.id
                && id <= state.next
                && m.version > 0
                && m.host > 0
                && m.members.contains_key(&m.host)
                && m.members.len() <= 32
                && (5..=240).contains(&m.duration)
                && (0..=limit - m.duration).contains(&m.start)
                && model::clean(&m.agenda, 500),
            "Испорчена карточка встречи"
        );
        for (&rid, p) in &m.members {
            ensure!(
                rid != 0
                    && p.spans.len() <= m.duration as usize
                    && p.charged <= p.spans.len()
                    && p.charged == p.event_refs.len()
                    && p.arrival
                        .is_none_or(|v| (m.start..m.start + m.duration).contains(&v))
                    && p.proposal
                        .is_none_or(|v| (0..=limit - m.duration).contains(&v)),
                "Испорчен учёт посещения"
            );
            let mut prev = m.start;
            for (i, &(a, b)) in p.spans.iter().enumerate() {
                ensure!(
                    prev <= a && a < b && b <= m.start.saturating_add(m.duration),
                    "Испорчен интервал посещения"
                );
                prev = b;
                if i < p.charged {
                    let ok:bool=c.query_row("SELECT EXISTS(SELECT 1 FROM events WHERE seq=? AND kind='action_resolved' AND subject=? AND t=? AND json_extract(payload,'$.intent')='Личное время' AND json_extract(payload,'$.actions[0].minutes')=?)",params![p.event_refs[i],rid,a,b-a],|r|r.get(0))?;
                    ensure!(ok, "Утеряна ссылка на фактическое участие");
                }
            }
        }
    }
    Ok(Some(state))
}
fn persist(c: &Connection, s: &Calendar) -> Result<()> {
    c.execute("INSERT INTO calendar120_state VALUES(1,?1) ON CONFLICT(id) DO UPDATE SET data=excluded.data",[serde_json::to_string(s)?])?;
    Ok(())
}
fn event(c: &Connection, at: i64, e: &Event) -> Result<i64> {
    c.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES(?1,?2,?3,?4)",
        params![at, e.kind(), e.subject(), serde_json::to_string(e)?],
    )?;
    Ok(c.last_insert_rowid())
}
fn world(c: &Connection) -> Result<World> {
    let mut w = World::default();
    let mut checked = SavedReplay::read(c)?;
    let mut st = c.prepare("SELECT seq,t,payload FROM events ORDER BY seq")?;
    let mut rows = st.query([])?;
    while let Some(r) = rows.next()? {
        checked.apply(
            &mut w,
            r.get(0)?,
            SimTime(r.get(1)?),
            &serde_json::from_str(r.get_ref(2)?.as_str()?)?,
        )?;
    }
    checked.finish(&mut w)?;
    Ok(w)
}
fn scope(path: &Path, c: &Connection) -> Result<String> {
    let root = std::fs::canonicalize(path)?;
    let first: String = c.query_row("SELECT payload FROM events WHERE seq=1", [], |r| r.get(0))?;
    Ok(format!(
        "calendar:{:016x}:{:016x}",
        fnv1a(root.to_string_lossy().as_bytes()),
        fnv1a(first.as_bytes())
    ))
}
fn projection(s: &Calendar, w: &World, domain: &str, rev: i64, actor: u32) -> Value {
    let zone = s.zones.get(&actor).copied().unwrap_or(0);
    let people: Vec<_> = w
        .residents
        .values()
        .filter(|r| r.alive)
        .map(|r| json!({"id":r.id,"name":r.name}))
        .collect();
    let mut rooms = vec![];
    if s.enabled && w.residents.get(&actor).is_some_and(|r| r.alive) {
        for m in s.rooms.values() {
            let Some(p) = m.members.get(&actor).filter(|p| !p.withdrawn) else {
                continue;
            };
            let host = m.host == actor;
            let mut row = json!({"id":m.id,"host":m.host,"service":m.service,"agenda":m.agenda,"start":m.start,"local_start":m.start+zone,"duration":m.duration,"version":m.version,"finished":m.finished,
            "answer":p.answer,"arrival":p.arrival,"admitted":p.admitted,"attended_minutes":p.spans.iter().map(|(a,b)|b-a).sum::<i64>(),"event_refs":p.event_refs,
            "waiting":!m.finished&&p.arrival.is_some_and(|a|a<=w.now.0)&&p.spans.last().is_none_or(|&(_,b)|b!=w.now.0),"proposal":p.proposal,"work_conflict":w.residents.get(&actor).is_some_and(|r|(m.start..m.start+m.duration).any(|t|work(r,t)))});
            if host {
                row["participants"]=Value::Array(m.members.iter().map(|(&id,x)|json!({"id":id,"answer":x.answer,"proposal":x.proposal,"withdrawn":x.withdrawn,"admitted":x.admitted,"recording":x.recording,"minutes":x.spans.iter().map(|(a,b)|b-a).sum::<i64>()})).collect());
            }
            if host || p.recording {
                if let Some(text) = &m.minutes {
                    let timeline: Vec<_> = m
                        .members
                        .iter()
                        .filter(|(_, v)| !v.spans.is_empty())
                        .map(|(&rid, v)| json!({"resident_id":rid,"world_intervals":v.spans}))
                        .collect();
                    row["recording"] =
                        json!({"minutes":text,"kind":"local_transcript","timeline":timeline});
                }
            }
            rooms.push(row);
        }
    }
    json!({"enabled":s.enabled,"world_id":domain,"revision":rev,"now":w.now.0,"actor":actor,"zone":zone,"auto":s.auto.contains(&actor),"people":people,"rooms":rooms})
}
pub fn execute(db: &Path, i: Input) -> Result<Value> {
    let write = writable(&i);
    let flags = if write {
        OpenFlags::SQLITE_OPEN_READ_WRITE
    } else {
        OpenFlags::SQLITE_OPEN_READ_ONLY
    };
    let mut conn = Connection::open_with_flags(db, flags)?;
    conn.busy_timeout(std::time::Duration::from_secs(2))?;
    let tx = conn.transaction_with_behavior(if write {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    let w = world(&tx)?;
    let domain = scope(db, &tx)?;
    let mut state = load(&tx)?.unwrap_or_default();
    let rev = tx.query_row("SELECT MAX(seq) FROM events", [], |r| r.get::<_, i64>(0))?;
    let out = match i {
        Input::View { actor } => projection(&state, &w, &domain, rev, actor),
        Input::Act {
            actor,
            world_id,
            expected_revision,
            expected_now,
            request_id,
            op,
        } => {
            ensure!(world_id == domain, "Другой мир: перечитайте календарь");
            ensure!(
                (1..=96).contains(&request_id.len())
                    && request_id
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"-_:.".contains(&b)),
                "Некорректный request_id"
            );
            let draft: bool = tx.query_row(
                "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
                [],
                |r| r.get(0),
            )?;
            ensure!(!draft, "Сначала завершите создание мира в студии");
            tx.execute_batch(TABLES)?;
            let encoded = serde_json::to_string(&op)?;
            let old: Option<(u32, String, i64)> = tx
                .query_row(
                    "SELECT actor,op,seq FROM calendar120_requests WHERE scope=?1 AND request=?2",
                    params![domain, request_id],
                    |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
                )
                .optional()?;
            if let Some((a, o, seq)) = old {
                ensure!(
                    a == actor && o == encoded,
                    "request_id уже использован другой командой"
                );
                json!({"accepted":true,"repeated":true,"event_refs":if seq>0{vec![seq]}else{vec![]},"revision":rev,"cost_minutes":0})
            } else {
                ensure!(
                    expected_revision == rev && expected_now == w.now.0,
                    "Состояние изменилось: перечитайте календарь"
                );
                let before = serde_json::to_string(&state)?;
                state.command(&w, actor, &op)?;
                let changed = before != serde_json::to_string(&state)?;
                let seq = if changed {
                    // Do not expose meeting ids, addresses, private text, responses or other participants in public exports.
                    settle(&tx, &mut state, None)?;
                    let e = Event::God {
                        targets: vec![],
                        ops: vec![],
                        note: MARK.into(),
                    };
                    let n = event(&tx, w.now.0, &e)?;
                    state.seq = n;
                    persist(&tx, &state)?;
                    n
                } else {
                    rev
                };
                tx.execute(
                    "INSERT INTO calendar120_requests VALUES(?1,?2,?3,?4,?5)",
                    params![
                        domain,
                        request_id,
                        actor,
                        encoded,
                        if changed { seq } else { 0 }
                    ],
                )?;
                json!({"accepted":true,"changed":changed,"event_refs":if changed{vec![seq]}else{vec![]},"revision":seq,"cost_minutes":0})
            }
        }
    };
    tx.commit()?;
    Ok(out)
}
/// Intersect an actual host and participant's free minutes. No credit for invitations, promises, waiting or native work.
fn native_busy(c: &Connection, id: u32, l: i64, r: i64) -> Result<Vec<(i64, i64)>> {
    let mut q=c.prepare_cached("SELECT t, sum(max(0, CAST(json_extract(a.value,'$.minutes') AS INTEGER))) AS duration FROM events e, json_each(e.payload,'$.actions') a WHERE subject=?1 AND kind='action_resolved' AND t<?2 GROUP BY e.seq HAVING t+duration>?3")?;
    let ranges = q
        .query_map(params![id, r, l], |row| {
            let a: i64 = row.get(0)?;
            Ok((a, a.saturating_add(row.get(1)?)))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(ranges)
}
pub(crate) struct Runtime {
    state: Calendar,
    last: i64,
    dirty: bool,
}
pub(crate) fn runtime(store: &Store, w: &World) -> Result<Option<Runtime>> {
    Ok(load(store.calendar_db())?
        .filter(|s| s.enabled && s.rooms.values().any(|m| !m.finished))
        .map(|state| Runtime {
            state,
            last: w.now.0,
            dirty: false,
        }))
}
impl Runtime {
    pub fn advance(&mut self, store: &Store, w: &mut World, t: i64) -> Result<()> {
        if t <= self.last {
            return Ok(());
        }
        let l = self.last;
        self.last = t;
        self.state.decisions(w, l);
        self.dirty = true;
        for m in self
            .state
            .rooms
            .values_mut()
            .filter(|m| !m.finished && m.start < t)
        {
            let begin = l.max(m.start);
            let end = t.min(m.start + m.duration);
            if begin < end {
                let mut available = BTreeMap::new();
                for (&id, p) in &m.members {
                    if p.withdrawn
                        || p.answer != Answer::Accepted
                        || p.arrival.is_none_or(|a| a >= end)
                        || (m.service == Service::Zoom && !p.admitted)
                    {
                        continue;
                    }
                    let Some(person) = w.residents.get(&id).filter(|r| r.alive) else {
                        continue;
                    };
                    let taken = native_busy(store.calendar_db(), id, begin, end)?;
                    available.insert(
                        id,
                        (begin..end)
                            .map(|v| {
                                p.arrival.is_some_and(|a| a <= v)
                                    && !work(person, v)
                                    && (420..1380).contains(&SimTime(v).minute_of_day())
                                    && !w
                                        .paths
                                        .get(&id)
                                        .and_then(|path| path.booking.as_ref())
                                        .is_some_and(|b| {
                                            b.when.0 <= v && v < b.when.0.saturating_add(90)
                                        })
                                    && !taken.iter().any(|&(a, b)| a <= v && v < b)
                            })
                            .collect::<Vec<_>>(),
                    );
                }
                if let Some(host) = available.get(&m.host) {
                    let paired: Vec<bool> = (0..host.len())
                        .map(|i| {
                            available
                                .iter()
                                .any(|(&rid, bits)| rid != m.host && bits[i])
                        })
                        .collect();
                    for (&id, bits) in &available {
                        let who = m.members.get_mut(&id).unwrap();
                        for (i, &free) in bits.iter().enumerate() {
                            if !free || !host[i] || !paired[i] {
                                continue;
                            }
                            let at = begin + i as i64;
                            if let Some(span) = who.spans.last_mut().filter(|(_, b)| *b == at) {
                                span.1 += 1;
                            } else {
                                who.spans.push((at, at + 1));
                            }
                        }
                    }
                }
            }
            if t >= m.start + m.duration {
                m.finished = true
            }
        }
        settle(store.calendar_db(), &mut self.state, Some(w))?;
        Ok(())
    }
    pub fn save(&self, store: &Store) -> Result<()> {
        if self.dirty {
            persist(store.calendar_db(), &self.state)?;
        }
        Ok(())
    }
}
fn settle(c: &Connection, s: &mut Calendar, mut w: Option<&mut World>) -> Result<()> {
    for m in s.rooms.values_mut() {
        for (&id, p) in &mut m.members {
            if !m.finished && !p.withdrawn {
                continue;
            }
            while let Some(&(a, b)) = p.spans.get(p.charged) {
                let n = b - a;
                let mut action = ResolvedAction::new(Primitive::SpendTime {
                    activity: Activity::Socialize,
                    minutes: n,
                });
                action.ok = true;
                action.minutes = n;
                action.note = "Личное время учтено".into();
                action.effects = vec![(
                    id,
                    Delta::Stat {
                        stat: Stat::Mood,
                        d: ((n as f32) / 60.).min(2.),
                    },
                )];
                let ev = Event::ActionResolved {
                    id,
                    intent: "Личное время".into(),
                    actions: vec![action],
                };
                let seq = event(c, a, &ev)?;
                if let Some(world) = w.as_deref_mut() {
                    world.apply(SimTime(a), &ev)
                }
                p.event_refs.push(seq);
                p.charged += 1;
            }
        }
    }
    Ok(())
}
