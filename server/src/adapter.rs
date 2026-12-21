//! The only module that touches the `aiworld_core` simulation API. Everything else in the server
//! works with plain `serde_json::Value`s and the small types below.

use aiworld_core::business::pilot;
use aiworld_core::mind::{Brain, CacheMode};
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_core::time::SimTime;
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

/// What the client asked for in a run. Exactly one field must be set.
#[derive(Clone, Debug, Default, serde::Deserialize)]
pub struct RunSpec {
    pub days: Option<i64>,
    pub months: Option<u32>,
    pub until: Option<String>,
}

pub struct RunOutcome {
    pub from: String,
    pub to: String,
    pub stats: Value,
}

#[derive(Debug)]
pub enum RunError {
    /// The request itself is wrong (bad date, nothing to run).
    BadRequest(String),
    /// The run started and failed; the sim was reopened from the file.
    Failed(String),
}

/// Who thinks for the residents, chosen by a host program (the desktop app) instead of the environment.
#[derive(Clone, Debug)]
pub struct MindChoice {
    pub spec: String,
    pub providers: PathBuf,
    pub log: Option<PathBuf>,
    /// How many upcoming weekly reflections are asked of the models at once (0: one by one).
    pub parallel: usize,
}

static CHOICE: std::sync::RwLock<Option<MindChoice>> = std::sync::RwLock::new(None);

/// Sets (or clears) the choice every world opened from now on uses. Without one the server reads
/// the environment variables below.
pub fn set_mind_choice(c: Option<MindChoice>) {
    *CHOICE.write().unwrap() = c;
}

/// Who thinks for the residents is chosen with environment variables, so the server's own
/// interface stays unchanged: AIWORLD_MIND (`mock`, a name from providers.toml, or `mix:a,b`),
/// AIWORLD_PROVIDERS (default providers.toml), AIWORLD_LLM_LOG (optional raw-answer log file).
fn brain(pack: &Pack) -> anyhow::Result<Brain> {
    if let Some(c) = CHOICE.read().unwrap().clone() {
        return aiworld_core::llm::build_brain(&c.spec, &c.providers, pack, c.log.as_deref(), CacheMode::Record);
    }
    let spec = std::env::var("AIWORLD_MIND").unwrap_or_else(|_| "mock".into());
    let providers = PathBuf::from(std::env::var("AIWORLD_PROVIDERS").unwrap_or_else(|_| "providers.toml".into()));
    let log = std::env::var("AIWORLD_LLM_LOG").ok().map(PathBuf::from);
    aiworld_core::llm::build_brain(&spec, &providers, pack, log.as_deref(), CacheMode::Record)
}

pub fn open_sim(db: &Path, pack_dir: &Path) -> anyhow::Result<Sim> {
    let pack = Pack::load(pack_dir)?;
    let b = brain(&pack)?;
    let mut sim = Sim::open_saved(db, pack, b)?;
    // Commit a week at a time so a browser can follow a slow run and a failure loses at most a week.
    sim.chunk_days = Some(7);
    sim.prefetch = match CHOICE.read().unwrap().as_ref() {
        Some(c) if c.spec != "mock" => c.parallel,
        Some(_) => 0,
        None => std::env::var("AIWORLD_PARALLEL").ok().and_then(|v| v.parse().ok()).unwrap_or(0),
    };
    Ok(sim)
}

/// "YYYY-MM-DD HH:MM" for a raw event time.
pub fn format_time(t: i64) -> String {
    let st = SimTime(t);
    let m = st.minute_of_day();
    format!("{} {:02}:{:02}", st.date_string(), m / 60, m % 60)
}

/// R6 used to fetch several full dossiers every time a day changed. Give Scene
/// only the current open, shared records it can verify against the same snapshot.
/// Never include solo plans, biographies, observations, chats or draft history.
fn scene_records(sim: &Sim) -> Vec<Value> {
    use aiworld_core::projects::Status;
    let w = &sim.world;
    let today = w.now.date_string();
    let from = w.now.plus_days(-6).date_string();
    let alive = |id: u32| w.residents.get(&id).is_some_and(|r| r.alive);
    let mut records = Vec::new();
    for r in w.residents.values().filter(|r| r.alive) {
        let plans: Vec<_> = w.agendas.get(&r.id).into_iter()
            .flat_map(|a| &a.active)
            .filter(|p| p.to.is_some_and(|id| id != r.id && alive(id)))
            .map(|p| json!({"id":p.id, "to":p.to, "goal":p.goal, "next":p.next}))
            .collect();
        let latest = w.projects.for_member(r.id)
            .filter(|p| p.status == Status::Active && p.updated >= from && p.updated <= today
                && p.team.iter().copied().all(alive))
            .max_by_key(|p| (&p.updated, p.id));
        if plans.is_empty() && latest.is_none() {
            continue;
        }
        let projects: Vec<_> = latest.into_iter().map(|p| {
            let entries: Vec<_> = p.entries.iter().rev()
                .find(|e| p.team.contains(&e.author) && e.date <= p.updated && !e.text.trim().is_empty())
                .map(|e| json!({"date":e.date, "author":e.author, "text":e.text}))
                .into_iter().collect();
            json!({"id":p.id, "team":p.team, "status":p.status, "updated":p.updated,
                   "title":p.title, "brief":p.brief, "entries":entries})
        }).collect();
        records.push(json!({"id":r.id, "today":today, "plans":plans, "projects":projects}));
    }
    records
}

pub fn snapshot(sim: &Sim) -> Value {
    let w = &sim.world;
    let districts: Vec<Value> = sim.pack.world.district.iter().map(|d| json!({"id": d.id, "name": d.name})).collect();
    let residents: Vec<Value> = w
        .residents
        .values()
        .map(|r| {
            let mut diary = json!(r.diary);
            crate::culture_view::strings(&mut diary);
            let relations: Vec<Value> = r.relations.iter().map(|(id, c)| json!({"with": id, "closeness": c})).collect();
            json!({
                "id": r.id,
                "name": r.name,
                "sex": serde_json::to_value(r.sex).unwrap_or(Value::Null),
                "age": r.age(w.now),
                "alive": r.alive,
                "district": r.district,
                "city": r.city,
                "citizenship": r.citizenship,
                "net_worth_uah": aiworld_core::stats::net_worth(w, &sim.pack, r).total_uah,
                "profession": r.profession,
                "occupation": r.occupation,
                "cash_uah": r.cash_minor as f64 / 100.0,
                "wage_uah": r.wage_minor as f64 / 100.0,
                "lifestyle": serde_json::to_value(r.lifestyle).unwrap_or(Value::Null),
                "body": serde_json::to_value(r.body).unwrap_or(Value::Null),
                "traits": serde_json::to_value(r.traits).unwrap_or(Value::Null),
                "skill": r.skill,
                "relations": relations,
                "diary": diary,
                "has_strategy": w.society.has_strategy(r.id),
                "has_orders": w.society.has_orders(r.id),
                "has_reports": w.society.has_reports(r.id),
                "has_councils": w.groups.values().any(|g|g.members.contains(&r.id)),
                "has_plans": w.agendas.get(&r.id).is_some_and(|a|!a.active.is_empty()),
                "has_promises": w.agendas.get(&r.id).is_some_and(|a|a.active.iter().any(|p|p.to.is_some())),
                "has_projects": w.projects.for_member(r.id).any(|p|p.open()),
                "has_drafts": w.projects.for_member(r.id).any(|p|p.status==aiworld_core::projects::Status::Finished),
                "observed": r.observed, "attention":r.attention, "followers": r.followers,
                "following": r.following.iter().collect::<Vec<_>>(),
                "unread_messages": r.unread().filter(|m| m.at <= w.now).count(),
                "employer": r.employer.and_then(|b| w.businesses.get(&b)).map(|b| json!({"id": b.id, "name": b.name})),
                "owns_businesses": w.businesses.values().filter(|b| b.open && b.owner == r.id).map(|b| b.id).collect::<Vec<_>>(),
            })
        })
        .collect();
    let name = |id: u32| w.residents.get(&id).map(|r| r.name.clone()).unwrap_or_default();
    let businesses: Vec<Value> = w
        .businesses
        .values()
        .map(|b| {
            let mut entry = json!({
                "id": b.id,
                "name": b.name,
                "archetype": b.archetype,
                "archetype_ru": aiworld_core::i18n::archetype_ru(&b.archetype),
                "pitch": b.pitch,
                "owner": b.owner,
                "owner_name": name(b.owner),
                "city": b.city,
                "district": b.district,
                "open": b.open,
                "founded": b.founded.date_string(),
                "closed": b.closed.map(|t| t.date_string()),
                "cash_uah": b.cash_minor as f64 / 100.0,
                "employees": b.employees.keys().collect::<Vec<_>>(),
                "target_staff": b.target_staff,
                "revenue_last_uah": b.revenue_last as f64 / 100.0,
                "profit_last_uah": b.profit_last as f64 / 100.0,
                "reputation": b.reputation,
                "market_fit": b.fit,
                "stakes": b.stakes.iter().map(|(r, s)| json!({"resident": r, "name": name(*r), "pct": s * 100.0})).collect::<Vec<_>>(),
                "seeking_funding": b.funding_ask.map(|(a, e)| json!({"amount_uah": a as f64 / 100.0, "equity_pct": e * 100.0})),
            });
            if let Some(summary) = pilot_summary(sim, b) {
                entry["pilot"] = summary;
            }
            entry
        })
        .collect();
    let posts: Vec<Value> = w
        .posts
        .iter()
        .rev()
        .take(60)
        .map(|p| json!({"id": p.id, "author": p.author, "author_name": name(p.author), "text": p.text, "topic": p.topic, "likes": p.likes, "comments": p.comments, "date": p.at.date_string()}))
        .collect();
    json!({
        "seed": w.seed,
        "now_minutes": w.now.0,
        "date": w.now.date_string(),
        "digest": format!("{:016x}", w.digest()),
        "districts": districts,
        "residents": residents,
        "businesses": businesses,
        "posts": posts,
        "scene": scene_records(sim),
    })
}

/// Runs the world. On a failed run the core leaves the file unchanged but the in-memory state is
/// stale, so the sim is reopened from the file.
pub fn run(sim: &mut Sim, spec: &RunSpec, db: &Path, pack_dir: &Path) -> Result<RunOutcome, RunError> {
    let from = sim.world.now;
    let given = spec.days.is_some() as u8 + spec.months.is_some() as u8 + spec.until.is_some() as u8;
    if given != 1 {
        return Err(RunError::BadRequest("specify exactly one of: days, months, until".into()));
    }
    if spec.days.is_some_and(|d| d > 36_500) || spec.months.is_some_and(|m| m > 1_200) {
        return Err(RunError::BadRequest("run too long: at most 36500 days or 1200 months".into()));
    }
    let target = if let Some(n) = spec.days {
        from.plus_days(n)
    } else if let Some(m) = spec.months {
        let (y, mo, d) = from.ymd();
        let total = (y * 12 + mo as i32 - 1) + m as i32;
        SimTime::from_ymd(total / 12, (total % 12) as u32 + 1, d.min(28))
    } else {
        let s = spec.until.as_deref().unwrap_or_default();
        SimTime::parse(s).ok_or_else(|| RunError::BadRequest(format!("cannot parse date '{s}', expected YYYY-MM-DD")))?
    };
    if target <= from {
        return Err(RunError::BadRequest(format!("world is already at {}, target {} is not later", from.date_string(), target.date_string())));
    }
    match sim.run_until(target) {
        Ok(st) => Ok(RunOutcome {
            from: from.date_string(),
            to: target.date_string(),
            stats: json!({
                "reflections": st.reflections,
                "actions_ok": st.actions_ok,
                "actions_refused": st.actions_refused,
                "deaths": st.deaths,
                "distress": st.distress,
                "events": st.events,
            }),
        }),
        Err(e) => {
            if let Ok(fresh) = open_sim(db, pack_dir) {
                *sim = fresh;
            }
            Err(RunError::Failed(format!("{e:#}")))
        }
    }
}

#[derive(Clone)]
pub struct Paths {
    pub db: PathBuf,
    pub pack: PathBuf,
}

pub fn rankings(sim: &Sim, limit: usize) -> Value {
    aiworld_core::stats::rankings(&sim.world, &sim.pack, limit)
}

pub fn stats(sim: &Sim) -> Value {
    aiworld_core::stats::aggregates(&sim.world, &sim.pack)
}

pub fn dossier(sim: &Sim, id: u32) -> Result<Value, String> {
    let mut events = sim.store.events_of(id, true, 120).map_err(|e| format!("{e:#}"))?;
    // Use only a presentation copy for the timeline; never feed it into replay.
    for (_, event) in &mut events {
        if let aiworld_core::events::Event::ActionResolved { intent, actions, .. } = event
            && let [a] = actions.as_slice()
            && matches!(&a.culture, Some(aiworld_core::culture::Receipt::Adopt { .. }))
            && let aiworld_core::model::Primitive::Leisure { choice } = &a.primitive {
                *intent = choice.label();
        }
    }
    let mut v = aiworld_core::dossier::dossier(&sim.world, &sim.pack, id, &events).ok_or_else(|| format!("no resident {id}"))?;
    let generated = sim.world.residents[&id].portrait.as_ref().is_none_or(|p| p.biography.is_empty());
    crate::culture_view::dossier(&mut v, generated);
    Ok(v)
}

/// Applies the player's operations. The body is `{"targets": [ids] | "all", "ops": [...], "note": ""}`.
pub fn god(sim: &mut Sim, body: &Value) -> Result<Value, String> {
    let ops: Vec<aiworld_core::model::GodOp> = serde_json::from_value(body.get("ops").cloned().unwrap_or(Value::Null)).map_err(|e| format!("bad ops: {e}"))?;
    let targets: Vec<u32> = match body.get("targets") {
        Some(Value::String(s)) if s == "all" => sim.world.residents.values().filter(|r| r.alive).map(|r| r.id).collect(),
        Some(v) => serde_json::from_value(v.clone()).map_err(|e| format!("bad targets: {e}"))?,
        None => return Err("targets are required (a list of ids or \"all\")".into()),
    };
    if targets.len() > 5000 {
        return Err("too many targets".into());
    }
    let note = body.get("note").and_then(|v| v.as_str()).unwrap_or("");
    let n = targets.iter().filter(|t| sim.world.residents.contains_key(t)).count();
    sim.god(targets, ops, note).map_err(|e| format!("{e:#}"))?;
    Ok(json!({"ok": true, "touched": n, "date": sim.world.now.date_string()}))
}

pub fn exchange(sim: &Sim) -> Result<Value, String> {
    let q = sim.store.quotes().map_err(|e| format!("{e:#}"))?;
    Ok(aiworld_core::exchange::exchange(&sim.world, &q, 24))
}

/// Journal facts only. The first service receipt is not a quote, share trade, or
/// transfer of ownership. Never publish the set of residents who responded.
fn pilot_summary(sim: &Sim, b: &aiworld_core::world::Business) -> Option<Value> {
    let x = sim.world.pilots.get(b.id)?;
    Some(json!({
        "idea": x.terms.idea,
        "sold": x.sold, "seats": x.terms.seats, "net_minor": x.net_minor(),
        "inactive": pilot::status(&sim.world, b, x).err(),
        "first": x.first.map(|(at, price)| json!({
            "kind": "company", "event": "service_sale", "company_id": b.id,
            "date": at.date_string(), "at": at.0, "price_minor": price,
        })),
    }))
}

pub fn company(sim: &Sim, id: u32) -> Result<Value, String> {
    let q = sim.store.quotes().map_err(|e| format!("{e:#}"))?;
    let mut card = aiworld_core::exchange::company(&sim.world, &q, id).ok_or_else(|| format!("no company {id}"))?;
    let b = &sim.world.businesses[&id];
    let source = |idea| {
        sim.world.initiatives.items.get(&idea).map(|item| {
            let c = &item.card;
            let field = aiworld_core::life::SUBJECTS.iter().find(|s| s.0 == c.field).map(|s| s.1);
            json!({"id": c.id, "title": c.title, "need": c.need, "field": c.field,
                "subject": field, "author": c.owner})
        })
    };
    if let Some(x) = sim.world.pilots.get(id) {
        let (offers, offer_count) = if pilot::status(&sim.world, b, x).is_ok() {
            pilot::alternatives(sim, b)
        } else {
            (vec![], 0)
        };
        card["pilot"] = json!({
            "summary": pilot_summary(sim, b), "source": source(x.terms.idea), "terms": x.terms,
            "started": x.started.date_string(), "stopped": x.stopped.map(|t| t.date_string()),
            "revenue_minor": x.revenue_minor, "commission_minor": x.commission_minor,
            "tax_minor": x.tax_minor, "refused": x.refused, "alternatives": x.alternatives,
            "offers": offers, "offer_count": offer_count,
        });
    } else {
        let choices: Vec<_> = pilot::proposals(sim, b).take(24)
            .map(|t| json!({"terms": t, "source": source(t.idea), "affordable": b.cash_minor >= t.setup_minor})).collect();
        if !choices.is_empty() {
            card["pilot_choices"] = json!(choices);
        }
    }
    Ok(card)
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PilotRequest {
    pub world_id: Option<String>,
    digest: String,
    now_minutes: i64,
    action: pilot::Action,
}

pub fn apply_pilot(sim: &mut Sim, id: u32, req: PilotRequest) -> Result<Value, String> {
    if req.now_minutes != sim.world.now.0 || req.digest != format!("{:016x}", sim.world.digest()) {
        return Err("Мир изменился. Проверьте решение ещё раз.".into());
    }
    sim.city_pilot(id, req.action).map(|seq| json!({"seq": seq})).map_err(|e| e.to_string())
}

pub fn news(sim: &Sim, limit: usize, min_importance: u64) -> Result<Value, String> {
    let q = sim.store.quotes().map_err(|e| format!("{e:#}"))?;
    let ev = sim.store.news_events(8000).map_err(|e| format!("{e:#}"))?;
    let items: Vec<Value> = aiworld_core::news::news(&sim.world, &sim.pack, &ev, &q, 5000)
        .into_iter()
        .filter(|i| i["importance"].as_u64().unwrap_or(1) >= min_importance)
        .take(limit)
        .collect();
    Ok(json!({"date": sim.world.now.date_string(), "items": items}))
}

/// Adds a person from real life. Body: `{"name","sex":"female|male","age","district"?,"profession"?,"cash_uah"?,"about"?,"real"?:true}`.
pub fn add_person(sim: &mut Sim, body: &Value) -> Result<Value, String> {
    let name = body.get("name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
    let sex = match body.get("sex").and_then(|v| v.as_str()).unwrap_or("").to_lowercase().as_str() {
        "female" | "f" => aiworld_core::model::Sex::Female,
        "male" | "m" => aiworld_core::model::Sex::Male,
        _ => return Err("sex must be \"female\" or \"male\"".into()),
    };
    let age = body.get("age").and_then(|v| v.as_u64()).ok_or("age is required")? as u32;
    let spec = aiworld_core::sim::PersonSpec {
        name,
        sex,
        age,
        district: body.get("district").and_then(|v| v.as_str()).map(String::from),
        profession: body.get("profession").and_then(|v| v.as_str()).map(String::from),
        cash_uah: body.get("cash_uah").and_then(|v| v.as_f64()),
        traits: None,
        about: body.get("about").and_then(|v| v.as_str()).unwrap_or("").chars().take(4000).collect(),
        real: body.get("real").and_then(|v| v.as_bool()).unwrap_or(true),
        brief: aiworld_core::casting::CastBrief::Realistic,
    };
    let id = sim.add_person(spec).map_err(|e| format!("{e:#}"))?;
    Ok(json!({"ok": true, "id": id, "date": sim.world.now.date_string()}))
}

/// Calls, retries, bad answers and tokens of every model since this world was opened.
pub fn usage(sim: &Sim) -> Value {
    let (made, used) = sim.prefetch_stats();
    json!({
        "models": sim.usage().into_iter().map(|(name, u)| json!({"name": name, "usage": u})).collect::<Vec<_>>(),
        "decision_limit":sim.decision_limit, "asked_ahead": made,
        "asked_ahead_used": used,
    })
}

#[cfg(test)]
mod scene_tests {
    use super::*;
    use aiworld_core::agenda::Plan;

    #[test]
    fn scene_is_a_projection_of_current_shared_plans_only() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let brain = Brain::new(Box::new(aiworld_core::mock::MockMind), CacheMode::Record);
        let mut sim = Sim::create(Path::new(":memory:"), Pack::load(&path).unwrap(), 26, 3, brain).unwrap();
        let plan = |id, to, goal: &str| Plan {
            id, to, goal: goal.to_owned(), next: "Встретиться".into(), steps: 0,
            date: "2019-01-02".into(), due: SimTime(1440),
        };
        sim.world.agendas.entry(1).or_default().active = vec![
            plan(1, None, "Личная цель"),
            plan(2, Some(2), "Общее дело"),
            plan(3, Some(3), "Закрытая линия"),
        ];
        sim.world.residents.get_mut(&3).unwrap().alive = false;
        let before = sim.world.digest();
        assert_eq!(snapshot(&sim)["scene"], json!([{
            "id":1, "today":"2019-01-01", "plans":[
                {"id":2, "to":2, "goal":"Общее дело", "next":"Встретиться"}
            ], "projects":[]
        }]));
        assert_eq!(sim.world.digest(), before);
    }
}
