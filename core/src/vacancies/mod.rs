//! Private local vacancy console. A contract is committed as one validated R6 journal record.
pub mod model;
use crate::{events::Event, replay::SavedReplay, time::SimTime, world::World};
use anyhow::{Context, Result, ensure};
use model::{Mode, Op, Record, Request, Site, Stage};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    hash::{DefaultHasher, Hash, Hasher},
    path::Path,
};
const MODE: &str = "vacancies132.enabled";
const NAMESPACE: &str = "vacancies132.world";
fn conn(path: &Path, write: bool) -> Result<Connection> {
    let c = Connection::open_with_flags(
        path,
        if write {
            OpenFlags::SQLITE_OPEN_READ_WRITE
        } else {
            OpenFlags::SQLITE_OPEN_READ_ONLY
        },
    )?;
    c.busy_timeout(std::time::Duration::from_secs(5))?;
    Ok(c)
}
fn key(c: &Connection, k: &str) -> Result<Option<String>> {
    Ok(
        c.query_row("SELECT value FROM meta WHERE key=?", [k], |r| r.get(0))
            .optional()?,
    )
}
fn set(c: &Connection, k: &str, v: &str) -> Result<()> {
    c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",params![k,v])?;
    Ok(())
}
fn tail(c: &Connection) -> Result<i64> {
    Ok(c.query_row("SELECT COALESCE(MAX(seq),0) FROM events", [], |r| r.get(0))?)
}
pub(crate) fn last(c: &Connection) -> Result<i64> {
    Ok(c.query_row(
        "SELECT COALESCE(MAX(seq),0) FROM events WHERE kind='vacancy132'",
        [],
        |r| r.get(0),
    )?)
}
pub(crate) fn stamp(c: &Connection) -> Result<Option<String>> {
    if key(c, MODE)?.as_deref() != Some("1") {
        return Ok(None);
    }
    let token = key(c, NAMESPACE)?.context("missing vacancy scope")?;
    let path: String = c.query_row(
        "SELECT file FROM pragma_database_list WHERE name='main'",
        [],
        |r| r.get(0),
    )?;
    let canonical = std::fs::canonicalize(path)?;
    let mut h = DefaultHasher::new();
    canonical.hash(&mut h);
    Ok(Some(format!("{}.{:016x}", token, h.finish())))
}
fn read(c: &Connection) -> Result<World> {
    let mut replay = SavedReplay::read(c)?;
    let mut w = World::default();
    let mut s = c.prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")?;
    let mut rows = s.query([])?;
    while let Some(r) = rows.next()? {
        let seq: i64 = r.get(0)?;
        let t = SimTime(r.get(1)?);
        let raw = r.get_ref(4)?.as_str()?;
        let e: Event =
            serde_json::from_str(raw).with_context(|| format!("ошибка журнала #{seq}"))?;
        ensure!(
            r.get_ref(2)?.as_str()? == e.kind() && r.get::<_, Option<u32>>(3)? == e.subject(),
            "неверный индекс события #{seq}"
        );
        replay.apply(&mut w, seq, t, &e)?;
    }
    replay.finish(&mut w)?;
    Ok(w)
}
fn status_inner(c: &Connection) -> Result<Value> {
    let w = read(c)?;
    let scope = stamp(c)?;
    let people: Vec<_> = w
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(w.now) >= 18)
        .map(|r| json!({"id":r.id,"name":r.name}))
        .collect();
    Ok(
        json!({"enabled":scope.is_some(),"scope":scope,"revision":tail(c)?,"now":w.now.0,"people":people}),
    )
}
pub fn status(db: &Path) -> Result<Value> {
    let mut c = conn(db, false)?;
    let tx = c.transaction()?;
    status_inner(&tx)
}
pub fn switch(db: &Path, on: bool) -> Result<Value> {
    let mut c = conn(db, true)?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    if on && key(&tx, NAMESPACE)?.is_none() {
        let token: String = tx.query_row("SELECT lower(hex(randomblob(16)))", [], |r| r.get(0))?;
        set(&tx, NAMESPACE, &token)?;
    }
    if on || key(&tx, MODE)?.is_some() {
        set(&tx, MODE, if on { "1" } else { "0" })?;
    }
    let v = status_inner(&tx)?;
    tx.commit()?;
    Ok(v)
}
pub(crate) fn check(w: &World, seq: i64, t: SimTime, r: &Record) -> Result<()> {
    ensure!(
        r.version == 1 && model::validate(w, t, seq, &r.req)? == r.hire,
        "некорректная квитанция найма #{seq}"
    );
    Ok(())
}
#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    Status,
    Enable,
    Disable,
    View {
        scope: String,
        actor: u32,
        site: Site,
        #[serde(default)]
        query: String,
    },
    Act {
        request: Request,
    },
}
pub fn dispatch(db: &Path, i: Intent) -> Result<Value> {
    match i {
        Intent::Status => status(db),
        Intent::Enable => switch(db, true),
        Intent::Disable => switch(db, false),
        Intent::View {
            scope,
            actor,
            site,
            query,
        } => view(db, &scope, actor, site, &query),
        Intent::Act { request } => act(db, request),
    }
}
pub fn view(db: &Path, scope: &str, actor: u32, site: Site, query: &str) -> Result<Value> {
    ensure!(query.chars().count() <= 100, "запрос слишком длинный");
    let mut c = conn(db, false)?;
    let tx = c.transaction()?;
    ensure!(
        stamp(&tx)?.as_deref() == Some(scope),
        "служба выключена или выбран другой мир"
    );
    let w = read(&tx)?;
    let p = w
        .residents
        .get(&actor)
        .filter(|p| p.alive && !p.real && p.age(w.now) >= 18)
        .context("житель не найден")?;
    let q = query.trim().to_lowercase();
    let mut jobs: Vec<_> = w
        .vacancies
        .jobs
        .values()
        .filter(|j| {
            j.terms.site == site
                && w.businesses.get(&j.terms.company).is_some_and(|x| x.open)
                && (j.open
                    || j.owner == actor
                    || w.vacancies
                        .apps
                        .values()
                        .any(|a| a.vacancy == j.id && a.candidate == actor))
                && format!("{} {} {}", j.terms.title, j.terms.duties, j.terms.city)
                    .to_lowercase()
                    .contains(&q)
        })
        .collect();
    jobs.sort_by_key(|j| {
        let priority = match site {
            Site::LinkedIn => {
                i64::from(p.relations.get(&j.owner).is_some_and(|v| *v > 0.0)) * 2
                    + i64::from(j.terms.city == p.city)
            }
            Site::Indeed => i64::from(j.terms.mode == Mode::Remote || j.terms.city == p.city),
        };
        std::cmp::Reverse((
            priority,
            if site == Site::Indeed {
                j.terms.wage_minor
            } else {
                0
            },
            j.id,
        ))
    });
    let apps: Vec<_> = w
        .vacancies
        .apps
        .values()
        .filter_map(|a| {
            let j = w.vacancies.jobs.get(&a.vacancy)?;
            let own = a.candidate == actor;
            let recruiter = j.owner == actor
                && w.businesses
                    .get(&j.terms.company)
                    .is_some_and(|x| x.open && x.owner == actor);
            if j.terms.site != site || (!own && !recruiter) {
                return None;
            }
            let mut v = json!(a);
            if !own && (!a.stage.pending() || !j.open) {
                v["cv"] = Value::Null;
            }
            Some(v)
        })
        .collect();
    let companies:Vec<_>=w.businesses.values().filter(|b|b.open&&b.owner==actor).map(|b|json!({"id":b.id,"name":b.name,"city":b.city,"staff":b.employees,"cash_minor":b.cash_minor})).collect();
    Ok(
        json!({"actor":actor,"scope":scope,"revision":tail(&tx)?,"now":w.now.0,"resume":w.vacancies.resumes.get(&actor),"employer":p.employer,"wage_minor":p.wage_minor,"wallet_minor":p.cash_minor,"city":p.city,"jobs":jobs,"applications":apps,"companies":companies}),
    )
}
pub fn act(db: &Path, r: Request) -> Result<Value> {
    ensure!(!r.id.starts_with("sim."), "зарезервированный запрос");
    let mut c = conn(db, true)?;
    let tx = c.transaction_with_behavior(TransactionBehavior::Immediate)?;
    ensure!(
        stamp(&tx)?.as_deref() == Some(&r.scope),
        "служба выключена или выбран другой мир"
    );
    let w = read(&tx)?;
    let rev = tail(&tx)?;
    if let Some(s) = w.vacancies.seen.get(&(r.scope.clone(), r.id.clone())) {
        let payload: String =
            tx.query_row("SELECT payload FROM events WHERE seq=?", [s], |x| x.get(0))?;
        ensure!(
            matches!(serde_json::from_str::<Event>(&payload)?,Event::Vacancy132{record} if record.req==r),
            "этот ключ уже связан с другой командой"
        );
        return Ok(json!({"event":s,"revision":rev,"repeated":true,"cash_delta":0}));
    }
    let seq = rev.checked_add(1).context("переполнение")?;
    let hire = model::validate(&w, w.now, seq, &r)?;
    let e = Event::Vacancy132 {
        record: Box::new(Record {
            version: 1,
            req: r,
            hire,
        }),
    };
    tx.execute(
        "INSERT INTO events(t,kind,subject,payload) VALUES(?,'vacancy132',NULL,?)",
        params![w.now.0, serde_json::to_string(&e)?],
    )?;
    ensure!(tx.last_insert_rowid() == seq, "конфликт версии мира");
    tx.commit()?;
    Ok(json!({"event":seq,"revision":seq,"repeated":false,"cash_delta":0}))
}
/// Opted-in residents may propose at most one stage per normal weekly turn. Owners publish
/// real vacancies explicitly; this path does not manufacture demand or auto-enrol candidates.
pub(crate) fn proposal(
    w: &World,
    id: u32,
    t: SimTime,
    scope: String,
    revision: i64,
) -> Option<Record> {
    let b = &w.vacancies;
    let p = w.residents.get(&id)?;
    if !p.alive || p.real || p.attention == Some(0) || !b.resumes.get(&id).is_some_and(|x| x.1) {
        return None;
    }
    let mut choices = Vec::new();
    let mut offers: Vec<_> = b
        .apps
        .values()
        .filter(|a| a.candidate == id && a.stage == Stage::Offered)
        .collect();
    offers.sort_by_key(|a| {
        std::cmp::Reverse((
            b.jobs
                .get(&a.vacancy)
                .map(|j| j.terms.wage_minor)
                .unwrap_or_default(),
            a.id,
        ))
    });
    for a in offers {
        let j = b.jobs.get(&a.vacancy)?;
        choices.push(
            if p.wage_minor <= 0 || j.terms.wage_minor > p.wage_minor.saturating_mul(11) / 10 {
                Op::Sign { application: a.id }
            } else {
                Op::Decline { application: a.id }
            },
        );
    }
    for a in b
        .apps
        .values()
        .filter(|a| b.jobs.get(&a.vacancy).is_some_and(|j| j.owner == id))
    {
        match a.stage {
            Stage::Applied => choices.push(Op::Interview { application: a.id }),
            Stage::Interviewed => choices.push(Op::Offer { application: a.id }),
            _ => {}
        }
    }
    // Company owners who explicitly chose the automated weekly path may advertise one
    // affordable, genuine opening. The same authorisation and budget checks run on replay.
    for firm in w.businesses.values().filter(|f| {
        f.owner == id
            && f.open
            && f.employees.len() < f.target_staff as usize
            && !b.jobs.values().any(|j| j.terms.company == f.id && j.open)
    }) {
        let site = if firm.id % 2 == 0 {
            Site::Indeed
        } else {
            Site::LinkedIn
        };
        let rate = firm.wage_minor.clamp(10000, 100000000);
        if firm.cash_minor / 3 >= rate {
            choices.push(Op::Post {
                terms: model::Terms {
                    company: firm.id,
                    site,
                    title: format!("Специалист · {}", firm.name),
                    duties: "Выполнять оплачиваемую работу по профилю компании".into(),
                    city: firm.city.clone(),
                    mode: if matches!(
                        firm.archetype.as_str(),
                        "consulting" | "software_startup" | "online_store"
                    ) {
                        Mode::Remote
                    } else {
                        Mode::Onsite
                    },
                    wage_minor: rate,
                },
            });
        }
    }
    for j in b
        .jobs
        .values()
        .filter(|j| j.open && j.owner != id && j.terms.wage_minor > p.wage_minor)
    {
        choices.push(Op::Apply { vacancy: j.id });
    }
    for op in choices {
        let req = Request {
            scope: scope.clone(),
            revision,
            id: format!("sim.{}.{}", id, t.0),
            actor: id,
            op,
        };
        if let Ok(hire) = model::validate(w, t, revision.checked_add(1)?, &req) {
            return Some(Record {
                version: 1,
                req,
                hire,
            });
        }
    }
    None
}
