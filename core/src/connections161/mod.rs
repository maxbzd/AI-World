//! Private, per-save voluntary introductions. A match is not a relationship.
//! Club and relationship history is never reconstructed from these preferences.
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, Sex},
    pack::Pack,
    rng::{Rng, fnv1a},
    sim::Sim,
    time::SimTime,
    world::Resident,
};
use anyhow::{Context, Result, bail, ensure};
use rusqlite::{Connection, OpenFlags};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};
const KEY: &str = "connections161.v1";
#[derive(Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Debug)]
#[serde(rename_all = "snake_case")]
pub enum Service {
    Tinder,
    Bumble,
}
impl Service {
    fn code(self) -> u8 {
        match self {
            Self::Tinder => 1,
            Self::Bumble => 2,
        }
    }
}
#[derive(Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Debug)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Friends,
    Dating,
}
#[derive(Clone, Serialize, Deserialize, Debug, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Switch { on: bool },
    Join { mode: Mode, autonomous: bool },
    Leave,
    Interest { peer: u32 },
    Decline { peer: u32 },
    Block { peer: u32 },
    End { peer: u32 },
    Invite { peer: u32 },
    Attend { peer: u32 },
}
#[derive(Clone, Serialize, Deserialize, Debug, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub scope: String,
    pub rev: u64,
    pub head: i64,
    pub minute: i64,
    pub id: String,
    pub actor: u32,
    pub service: Service,
    pub act: Action,
}
#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Input {
    Status,
    View { actor: u32, service: Service },
    Apply { request: Request },
}
#[derive(Clone, Serialize, Deserialize)]
struct Profile {
    mode: Mode,
    autonomous: bool,
}
#[derive(Clone, Default, Serialize, Deserialize)]
struct Pair {
    yes: BTreeSet<u32>,
    starter: Option<u32>,
    invited: Option<(u32, i64)>,
    closed: bool,
    last: Option<String>,
}
#[derive(Serialize, Deserialize, Default)]
#[serde(deny_unknown_fields)]
struct State {
    origin: u64,
    on: bool,
    rev: u64,
    profiles: BTreeMap<String, Profile>,
    pairs: BTreeMap<String, Pair>,
    blocks: BTreeSet<String>,
    busy: BTreeMap<u32, i64>,
    receipts: BTreeMap<String, (Request, Value)>,
}
fn profile(s: Service, a: u32) -> String {
    format!("{}:{a}", s.code())
}
fn duo(a: u32, b: u32) -> String {
    format!("{}:{}", a.min(b), a.max(b))
}
fn pair(s: Service, a: u32, b: u32) -> String {
    format!("{}:{}", s.code(), duo(a, b))
}
fn state(sim: &Sim) -> Result<State> {
    match sim.store.meta_get(KEY)? {
        Some(s) => {
            let st: State = serde_json::from_str(&s).context("Повреждены правила знакомств")?;
            ensure!(
                st.origin == sim.store.connection161_origin()?
                    && sim.store.meta_get("connections161.active")?.as_deref()
                        == Some(if st.on { "1" } else { "0" }),
                "Правила знакомств не соответствуют миру"
            );
            Ok(st)
        }
        None => {
            ensure!(
                sim.store.meta_get("connections161.active")?.is_none(),
                "Недостающие данные знакомств"
            );
            Ok(State {
                origin: sim.store.connection161_origin()?,
                ..Default::default()
            })
        }
    }
}
fn save(sim: &Sim, s: &State) -> Result<()> {
    sim.store.meta_set(KEY, &serde_json::to_string(s)?)
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Opt76 {
    frequency: Freq,
    different_only: bool,
    activities: bool,
    express: bool,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Old48 {
    frequency: Freq,
    different_only: bool,
}
#[derive(Clone, Copy, PartialEq, Deserialize)]
enum Freq {
    Off,
    Rare,
    Regular,
    Occasional,
}
#[derive(Clone, Copy)]
struct Policy {
    freq: Freq,
    diff: bool,
}
fn policy(sim: &Sim) -> Result<Policy> {
    let required = sim.store.meta_get("relationships.required")?;
    ensure!(
        required.as_deref().is_none_or(|x| x == "1"),
        "Неизвестная версия настроек отношений"
    );
    if let Some(x) = sim.store.meta_get("relationships.v1")? {
        let o: Opt76 = serde_json::from_str(&x)?;
        let _ = (o.activities, o.express);
        return Ok(Policy {
            freq: o.frequency,
            diff: o.different_only,
        });
    }
    ensure!(
        required.is_none(),
        "Не найдены обязательные настройки отношений"
    );
    if let Some(x) = sim.store.meta_get("lab48.v1")? {
        let o: Old48 = serde_json::from_str(&x)?;
        ensure!(
            o.frequency != Freq::Occasional,
            "Неверный формат старой политики"
        );
        return Ok(Policy {
            freq: o.frequency,
            diff: o.different_only,
        });
    }
    Ok(Policy {
        freq: Freq::Regular,
        diff: false,
    })
}
fn adult(r: &Resident, t: SimTime) -> bool {
    let (y, m, d) = r.born.ymd();
    r.alive && !r.real && r.age(t) >= 18 && t.ymd() >= (y + 18, m, d)
}
fn ancestry(w: &crate::world::World, id: u32) -> Option<BTreeSet<u32>> {
    let mut seen = BTreeSet::new();
    let mut stack = vec![id];
    while let Some(i) = stack.pop() {
        if !seen.insert(i) {
            continue;
        }
        let r = w.residents.get(&i)?;
        for p in [r.mother, r.father].into_iter().flatten() {
            if w.residents.get(&p)?.born >= r.born {
                return None;
            }
            stack.push(p);
        }
    }
    Some(seen)
}
fn kin(w: &crate::world::World, a: u32, b: u32) -> bool {
    ancestry(w, a)
        .zip(ancestry(w, b))
        .is_none_or(|(x, y)| !x.is_disjoint(&y))
}
fn likes(seed: u64, a: u32, sex: Sex) -> bool {
    match Rng::keyed(seed, &[0x48_6964, a as u64]).range(0, 8) {
        0 => false,
        1 | 2 => sex == Sex::Female,
        3 | 4 => sex == Sex::Male,
        _ => true,
    }
}
fn permitted(sim: &Sim, st: &State, s: Service, a: u32, b: u32, t: SimTime, p: Policy) -> bool {
    let Some((x, y)) = sim.world.residents.get(&a).zip(sim.world.residents.get(&b)) else {
        return false;
    };
    let Some((u, v)) = st
        .profiles
        .get(&profile(s, a))
        .zip(st.profiles.get(&profile(s, b)))
    else {
        return false;
    };
    if a == b
        || !st.on
        || !adult(x, t)
        || !adult(y, t)
        || kin(&sim.world, a, b)
        || u.mode != v.mode
        || st.blocks.contains(&duo(a, b))
        || st.pairs.get(&pair(s, a, b)).is_some_and(|q| q.closed)
    {
        return false;
    }
    u.mode == Mode::Friends
        || (p.freq != Freq::Off
            && (!p.diff || x.sex != y.sex)
            && !x.marital.paired()
            && !y.marital.paired()
            && x.partner.is_none()
            && y.partner.is_none()
            && likes(st.origin, a, y.sex)
            && likes(st.origin, b, x.sex))
}
fn head(path: &Path) -> Result<i64> {
    let c = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    Ok(c.query_row("SELECT coalesce(max(seq),0) FROM events", [], |r| r.get(0))?)
}
fn stamp(path: &Path, sim: &Sim) -> Result<String> {
    let p = path.canonicalize()?;
    Ok(format!(
        "world-{:016x}",
        fnv1a(format!("{}:{}", p.display(), sim.world.seed).as_bytes())
    ))
}
fn header(st: &State, scope: &str, h: i64, t: SimTime) -> Value {
    json!({"scope":scope,"rev":st.rev,"head":h,"minute":t.0,"on":st.on})
}
fn side(st: &State, s: Service, a: u32, b: u32, t: SimTime) -> Value {
    if let Some(q) = st.pairs.get(&pair(s, a, b)) {
        let pending = q.invited.filter(|(_, until)| *until >= t.0);
        json!({"interested":q.yes.contains(&a),"mutual":q.yes.len()==2,"can_invite":q.yes.len()==2&&(s==Service::Tinder||q.starter==Some(a))&&pending.is_none(),"asked":pending.map(|x|x.0==a),"last":q.last})
    } else {
        json!({"interested":false,"mutual":false,"can_invite":false,"asked":null,"last":null})
    }
}
fn visible(sim: &Sim, st: &State, s: Service, a: u32, t: SimTime, p: Policy) -> Value {
    let mut cards = Vec::new();
    for (id, r) in &sim.world.residents {
        if permitted(sim, st, s, a, *id, t, p) {
            cards.push(json!({"id":id,"name":r.name,"connection":side(st,s,a,*id,t)}))
        }
    }
    json!({"profile":st.profiles.get(&profile(s,a)),"cards":cards})
}
fn names(act: &Action, b: u32) -> bool {
    match act {
        Action::Interest { peer }
        | Action::Invite { peer }
        | Action::Attend { peer }
        | Action::Decline { peer }
        | Action::End { peer }
        | Action::Block { peer } => *peer == b,
        _ => false,
    }
}
fn forget(st: &mut State, s: Service, a: u32) {
    st.receipts
        .retain(|_, (r, _)| r.service != s || (r.actor != a && !names(&r.act, a)));
    st.profiles.remove(&profile(s, a));
    let pre = format!("{}:", s.code());
    for (k, q) in st.pairs.iter_mut() {
        if k.starts_with(&pre) && k.split(':').skip(1).any(|n| n.parse::<u32>() == Ok(a)) {
            q.yes.clear();
            q.starter = None;
            q.invited = None;
            q.last = None;
        }
    }
}
fn blockpair(st: &mut State, a: u32, b: u32) {
    st.receipts.retain(|_, (r, _)| {
        !((r.actor == a && names(&r.act, b)) || (r.actor == b && names(&r.act, a)))
    });
    st.blocks.insert(duo(a, b));
    for svc in [Service::Tinder, Service::Bumble] {
        st.pairs.insert(
            pair(svc, a, b),
            Pair {
                closed: true,
                ..Default::default()
            },
        );
    }
}
fn apply(
    sim: &mut Sim,
    st: &mut State,
    a: u32,
    s: Service,
    act: &Action,
    t: SimTime,
    p: Policy,
) -> Result<Value> {
    let mut meeting = None;
    if let Action::Switch { on } = act {
        ensure!(a == 0, "Только владелец меняет режим");
        if !on {
            st.profiles.clear();
            st.receipts.clear();
            for q in st.pairs.values_mut() {
                q.yes.clear();
                q.starter = None;
                q.invited = None;
                q.last = None;
            }
        }
        st.on = *on;
        sim.store
            .meta_set("connections161.active", if *on { "1" } else { "0" })?;
        return Ok(json!({"on":on}));
    }
    ensure!(st.on, "Эксперимент выключен");
    ensure!(
        sim.world.residents.get(&a).is_some_and(|r| adult(r, t)),
        "Доступно только вымышленному взрослому жителю"
    );
    match *act {
        Action::Switch { .. } => unreachable!(),
        Action::Join { mode, autonomous } => {
            if mode == Mode::Dating {
                ensure!(p.freq != Freq::Off, "Новые знакомства выключены");
            }
            if st
                .profiles
                .get(&profile(s, a))
                .is_some_and(|u| u.mode != mode)
            {
                forget(st, s, a)
            }
            st.profiles
                .insert(profile(s, a), Profile { mode, autonomous });
        }
        Action::Leave => forget(st, s, a),
        Action::Block { peer } => {
            ensure!(
                a != peer && sim.world.residents.get(&peer).is_some_and(|r| adult(r, t)),
                "Недоступный контакт"
            );
            blockpair(st, a, peer);
        }
        Action::Decline { peer } | Action::End { peer } => {
            ensure!(
                a != peer
                    && sim.world.residents.contains_key(&peer)
                    && (st.pairs.contains_key(&pair(s, a, peer))
                        || permitted(sim, st, s, a, peer, t, p)),
                "Недоступный контакт"
            );
            blockpair(st, a, peer);
        }
        Action::Interest { peer } | Action::Invite { peer } | Action::Attend { peer } => {
            ensure!(permitted(sim, st, s, a, peer, t, p), "Недоступный контакт");
            let q = st.pairs.entry(pair(s, a, peer)).or_default();
            match *act {
                Action::Interest { .. } => {
                    ensure!(q.yes.insert(a), "Этот выбор уже сохранён");
                    if q.yes.len() == 2 {
                        q.starter = Some(peer)
                    }
                }
                Action::Invite { .. } => {
                    if st
                        .profiles
                        .get(&profile(s, a))
                        .is_some_and(|v| v.mode == Mode::Dating)
                        && p.freq == Freq::Occasional
                    {
                        ensure!(
                            Rng::keyed(
                                st.origin,
                                &[0x76_6964, a as u64, t.0.div_euclid(1440) as u64]
                            )
                            .range(0, 3)
                                == 0,
                            "Сегодня житель не хочет приглашать"
                        );
                    }
                    ensure!(
                        q.yes.len() == 2 && (s == Service::Tinder || q.starter == Some(a)),
                        "Сначала нужен взаимный интерес и право первого приглашения"
                    );
                    ensure!(
                        q.invited.is_none_or(|(_, u)| u < t.0),
                        "Уже есть приглашение"
                    );
                    q.invited = Some((a, t.0 + 7 * 1440));
                }
                Action::Attend { .. } => {
                    ensure!(
                        q.yes.len() == 2
                            && q.invited.is_some_and(|(from, u)| from == peer && u >= t.0),
                        "Нет действующего встречного приглашения"
                    );
                    let (x, y) = (&sim.world.residents[&a], &sim.world.residents[&peer]);
                    ensure!(
                        x.city == y.city
                            && x.away_now(t).is_none()
                            && y.away_now(t).is_none()
                            && !x.deployed
                            && !y.deployed
                            && x.jail_until.is_none_or(|u| u <= t)
                            && y.jail_until.is_none_or(|u| u <= t),
                        "Сейчас встреча невозможна"
                    );
                    for who in [a, peer] {
                        ensure!(
                            st.busy.get(&who).copied().unwrap_or(i64::MIN) <= t.0
                                && !occupied(
                                    sim,
                                    who,
                                    t,
                                    if x.district == y.district { 120 } else { 190 }
                                )?,
                            "Время занято"
                        )
                    }
                    let actions = sim.act_owned161(
                        a,
                        "Встреча в свободное время",
                        vec![Primitive::Meet {
                            who: peer,
                            place: "общественное место".into(),
                        }],
                        t,
                    )?;
                    let m = actions.first().context("Судья не дал результата")?;
                    ensure!(m.ok, "Встреча не началась");
                    let met = m.effects.iter().any(|(id, d)| {
                        *id == peer && matches!(d,Delta::Relation{with,..} if *with==a)
                    });
                    let end = t.0 + m.minutes;
                    sim.connections161_until = sim.connections161_until.max(end);
                    sim.store.meta_set(
                        "connections161.until",
                        &sim.connections161_until.to_string(),
                    )?;
                    sim.store
                        .meta_set(&format!("connections161.busy.{a}"), &end.to_string())?;
                    st.busy.insert(a, end);
                    if met {
                        sim.store
                            .meta_set(&format!("connections161.busy.{peer}"), &end.to_string())?;
                        st.busy.insert(peer, end);
                    }
                    q.invited = None;
                    q.last = Some(if met { "met" } else { "no_show" }.into());
                    meeting = Some(json!({"attended":met,"minutes":m.minutes}));
                }
                _ => unreachable!(),
            }
        }
    }
    Ok(json!({"accepted":true,"meeting":meeting}))
}
pub fn handle(db: &Path, pack: &Path, input: Input) -> Result<Value> {
    let h = head(db)?;
    let mut sim = Sim::open_saved(
        db,
        Pack::load(pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    if matches!(&input, Input::Apply { .. }) {
        sim.store.begin_connections161()?
    } else {
        sim.store.begin()?
    }
    let result = (|| {
        ensure!(
            h == sim.store.connection161_head()?
                && sim
                    .store
                    .meta_get("now")?
                    .and_then(|v| v.parse::<i64>().ok())
                    == Some(sim.world.now.0),
            "Мир изменился; откройте снова"
        );
        let scope = stamp(db, &sim)?;
        let t = sim.world.now;
        let mut st = state(&sim)?;
        ensure!(
            sim.store.meta_get("studio")?.as_deref() != Some("pending"),
            "Сначала завершите создание мира"
        );
        match input {
            Input::Status => {
                let mut v = header(&st, &scope, h, t);
                v["actors"] = json!(
                    sim.world
                        .residents
                        .values()
                        .filter(|r| adult(r, t))
                        .map(|r| json!({"id":r.id,"name":r.name}))
                        .collect::<Vec<_>>()
                );
                Ok(v)
            }
            Input::View { actor, service } => {
                ensure!(
                    sim.world.residents.get(&actor).is_some_and(|r| adult(r, t)),
                    "Недоступный житель"
                );
                let mut v = header(&st, &scope, h, t);
                match policy(&sim) {
                    Ok(p) => v["view"] = visible(&sim, &st, service, actor, t, p),
                    Err(_) => {
                        v["warning"] = json!(
                            "Настройки отношений повреждены. Поиск недоступен; можно уйти с площадки."
                        );
                        v["view"] =
                            json!({"profile":st.profiles.get(&profile(service,actor)),"cards":[]})
                    }
                }
                Ok(v)
            }
            Input::Apply { request: r } => {
                ensure!(r.scope == scope, "Запрос из другого мира");
                ensure!(
                    (1..=96).contains(&r.id.len())
                        && r.id
                            .bytes()
                            .all(|c| c.is_ascii_alphanumeric() || b"-_.".contains(&c)),
                    "Неверный идентификатор"
                );
                if let Some((old, _)) = st.receipts.get(&r.id) {
                    ensure!(*old == r, "Повтор с другими параметрами");
                    return Ok(json!({"replayed":true,"accepted":true}));
                }
                ensure!(
                    r.rev == st.rev && r.head == h && r.minute == t.0,
                    "Мир изменился; откройте снова"
                );
                let p = match r.act {
                    Action::Leave
                    | Action::Block { .. }
                    | Action::End { .. }
                    | Action::Decline { .. }
                    | Action::Switch { on: false } => policy(&sim).unwrap_or(Policy {
                        freq: Freq::Off,
                        diff: true,
                    }),
                    _ => policy(&sim)?,
                };
                let v = apply(&mut sim, &mut st, r.actor, r.service, &r.act, t, p)?;
                st.rev = st.rev.checked_add(1).context("Слишком много записей")?;
                st.receipts.insert(r.id.clone(), (r, json!({})));
                if st.receipts.len() > 256 {
                    if let Some(id) = st
                        .receipts
                        .iter()
                        .min_by_key(|(_, v)| v.0.rev)
                        .map(|(k, _)| k.clone())
                    {
                        st.receipts.remove(&id);
                    }
                }
                save(&sim, &st)?;
                Ok(v)
            }
        }
    })();
    match result {
        Ok(v) => {
            sim.store.commit()?;
            Ok(v)
        }
        Err(e) => {
            sim.store.rollback()?;
            Err(e)
        }
    }
}

fn occupied(sim: &Sim, who: u32, t: SimTime, duration: i64) -> Result<bool> {
    if sim
        .world
        .paths
        .get(&who)
        .and_then(|p| p.booking.as_ref())
        .is_some_and(|b| b.when.0 < t.0 + duration && b.when.0.saturating_add(190) > t.0)
    {
        return Ok(true);
    }
    sim.store.connection161_occupied(who, t, duration)
}
pub(crate) fn in_meeting(sim: &Sim, who: u32, t: SimTime) -> Result<bool> {
    if t.0 >= sim.connections161_until {
        return Ok(false);
    }
    Ok(sim
        .store
        .meta_get(&format!("connections161.busy.{who}"))?
        .map(|s| s.parse::<i64>())
        .transpose()?
        .is_some_and(|end| end > t.0))
}

// A resident may delegate ordinary weekly choices, separately for each service.
// Never auto-enrol. A refusal and a decision to do nothing are valid outcomes.
pub(crate) fn weekly(sim: &mut Sim, a: u32, t: SimTime) -> Result<bool> {
    if !sim.connections161_live {
        return Ok(false);
    }
    let mut st = state(sim)?;
    if !st.on || !sim.world.residents.get(&a).is_some_and(|r| adult(r, t)) {
        return Ok(false);
    }
    let p = match policy(sim) {
        Ok(p) => p,
        Err(_) => return Ok(false),
    }; // Fail closed for new choices, not for the rest of the city.
    let day = t.0.div_euclid(1440);
    for s in [Service::Tinder, Service::Bumble] {
        let Some(pr) = st.profiles.get(&profile(s, a)).filter(|x| x.autonomous) else {
            continue;
        };
        let mut rng = Rng::keyed(st.origin, &[161, a as u64, day as u64, s.code() as u64]);
        let frequency = if pr.mode == Mode::Friends {
            Freq::Regular
        } else {
            p.freq
        };
        if frequency == Freq::Off
            || rng.range(
                0,
                match frequency {
                    Freq::Rare => 5,
                    Freq::Occasional => 3,
                    _ => 2,
                },
            ) != 0
        {
            continue;
        }
        let mut peers: Vec<_> = sim
            .world
            .residents
            .keys()
            .copied()
            .filter(|b| permitted(sim, &st, s, a, *b, t, p))
            .collect();
        if peers.is_empty() {
            continue;
        }
        // Prefer an outstanding invitation over browsing a fresh card. Only mutual
        // contacts enter this set, so pending one-sided likes stay private.
        peers.sort_by_key(|b| {
            let q = st.pairs.get(&pair(s, a, *b));
            let tier =
                if q.is_some_and(|x| x.invited.is_some_and(|(from, u)| from == *b && u >= t.0)) {
                    0
                } else if q.is_some_and(|x| x.yes.len() == 2) {
                    1
                } else {
                    2
                };
            (tier, crate::rng::mix(t.0 as u64 ^ a as u64, *b as u64))
        });
        let b = peers[0];
        let q = st.pairs.get(&pair(s, a, b)).cloned().unwrap_or_default();
        let action = if q.invited.is_some_and(|(from, u)| from == b && u >= t.0) {
            if rng.range(0, 4) == 0 {
                Action::Decline { peer: b }
            } else {
                Action::Attend { peer: b }
            }
        } else if q.yes.len() == 2 {
            if (s == Service::Bumble && q.starter != Some(a))
                || q.invited.is_some_and(|(_, u)| u >= t.0)
            {
                continue;
            }
            if pr.mode == Mode::Dating
                && p.freq == Freq::Occasional
                && Rng::keyed(st.origin, &[0x76_6964, a as u64, day as u64]).range(0, 3) != 0
            {
                continue;
            }
            Action::Invite { peer: b }
        } else if !q.yes.contains(&a) {
            if rng.range(0, 6) == 0 {
                Action::Decline { peer: b }
            } else {
                Action::Interest { peer: b }
            }
        } else {
            continue;
        };
        // A native Meet can be unaffordable or a participant can be busy. Do not
        // emit a partial private receipt for a failed action. Check before calling
        // the judge; any unexpected storage failure must roll back the game chunk.
        if matches!(action, Action::Attend { .. }) {
            let (x, y) = (&sim.world.residents[&a], &sim.world.residents[&b]);
            if x.city != y.city
                || x.away_now(t).is_some()
                || y.away_now(t).is_some()
                || x.deployed
                || y.deployed
                || x.jail_until.is_some_and(|z| z > t)
                || y.jail_until.is_some_and(|z| z > t)
                || [a, b]
                    .iter()
                    .any(|z| st.busy.get(z).is_some_and(|n| *n > t.0))
            {
                continue;
            }
            let dur = if x.district == y.district { 120 } else { 190 };
            if occupied(sim, a, t, dur)? || occupied(sim, b, t, dur)? {
                continue;
            }
            if x.district != y.district
                && x.cash_minor < (6000.0 * sim.pack.inflation_at(t)).round() as i64
            {
                continue;
            }
        }
        let v = apply(sim, &mut st, a, s, &action, t, p)?;
        st.rev = st.rev.checked_add(1).context("Слишком много записей")?;
        save(sim, &st)?;
        return Ok(!v["meeting"].is_null());
    }
    Ok(false)
}

#[cfg(test)]
mod tests;
