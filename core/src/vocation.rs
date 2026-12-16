//! Duties derive from a typed field and schedule, not substring matches on a free name.
//! No migration: derive history from Born, Portrait, Session and settled pay records.
pub mod careers;

use crate::{model::*, rng::Rng, time::SimTime, world::Resident};

/// This is a conditional choice after drawing an adult working in the pack. In particular
/// no career replaces school, retirement, unemployment, founder or independent work.
pub(crate) fn specialize(
    seed: u64,
    id: u32,
    title: &mut String,
    job: &mut Option<Occupation>,
    wage: &mut i64,
) -> bool {
    if *wage <= 0
        || matches!(
            title.as_str(),
            "student" | "pensioner" | "unemployed" | "freelancer" | "entrepreneur"
        )
    {
        return false;
    }
    let mut rng = Rng::keyed(seed, &[0x445354, id.into()]);
    let options: &[(&str, &str)] = match title.as_str() {
        "factory_worker" | "builder" | "repairman" if rng.chance(0.46) => &[
            ("Оператор линии", "mechanics"),
            ("Сборщик электроприборов", "electronics"),
            ("Контролёр качества на заводе", "testing"),
            ("Мастер смены", "operations"),
        ],
        "office_worker" | "manager" | "accountant" | "it_support" if rng.chance(0.28) => &[
            ("Табельщик на предприятии", "spreadsheets"),
            ("Специалист отдела закупок", "procurement"),
            ("Расчётчик зарплаты", "accounting"),
            ("Аналитик службы поддержки", "data"),
        ],
        _ if rng.chance(
            if matches!(
                title.as_str(),
                "artist_designer" | "journalist" | "marketer"
            ) {
                0.4
            } else {
                0.08
            },
        ) =>
        {
            &[
                ("Фотомодель", "photo"),
                ("Подиумная модель", "dance"),
                ("Автор канала", "writing"),
                ("Стример", "video"),
                ("Актёр", "acting"),
                ("Певец", "singing"),
                ("Музыкант", "music"),
                ("Режиссёр сцены", "acting"),
                ("Художник по свету", "electronics"),
                ("Звукорежиссёр", "music"),
            ]
        }
        _ => return false,
    };
    let (name, field) = *rng.pick(options);
    let schedule = match field {
        "mechanics" | "electronics" | "testing" | "operations" if rng.chance(0.72) => {
            WorkSchedule::Shifts
        }
        "writing" | "photo" | "dance" | "video" | "singing" | "music" | "acting"
            if rng.chance(0.20) =>
        {
            WorkSchedule::Freelance
        }
        _ if rng.chance(0.35) => WorkSchedule::PartTime,
        _ => WorkSchedule::FullTime,
    };
    match schedule {
        WorkSchedule::Freelance => *wage = 0,
        WorkSchedule::PartTime => *wage /= 2,
        _ => {}
    }
    *title = name.into();
    *job = Some(Occupation {
        field: field.into(),
        schedule,
    });
    true
}

pub(crate) fn schedule(r: &Resident) -> Option<WorkSchedule> {
    if let Some(o) = &r.occupation {
        return Some(o.schedule);
    }
    match r.profession.as_deref()? {
        "unemployed" | "student" | "pensioner" => None,
        "freelancer" if r.wage_minor <= 0 => Some(WorkSchedule::Freelance),
        _ => Some(WorkSchedule::FullTime),
    }
}

pub fn work_minutes(r: &Resident, day: SimTime) -> i64 {
    // A new hire must not gain a full previous week of practice in the new field.
    if r.job_since
        .is_some_and(|start| day.0.div_euclid(MIN_PER_DAY) < start.0.div_euclid(MIN_PER_DAY))
    {
        return 0;
    }
    schedule(r).map_or(0, |s| s.minutes(day))
}

// The cast sees pack identifiers, while hand-entered names should pass through verbatim.
pub(crate) fn title(key: &str) -> &str {
    match key {
        "software_developer" => "Разработчик ПО",
        "it_support" => "ИТ-поддержка",
        "engineer" => "Инженер",
        "teacher" => "Учитель",
        "university_lecturer" => "Преподаватель вуза",
        "kindergarten_worker" => "Воспитатель",
        "nurse" => "Медсестра",
        "doctor" => "Врач",
        "dentist" => "Стоматолог",
        "pharmacist" => "Фармацевт",
        "driver" => "Водитель",
        "taxi_driver" => "Таксист",
        "courier" => "Курьер",
        "shop_assistant" => "Продавец",
        "cashier" => "Кассир",
        "waiter" => "Официант",
        "cook" => "Повар",
        "office_worker" => "Офисный работник",
        "accountant" => "Бухгалтер",
        "manager" => "Менеджер",
        "sales_manager" => "Менеджер по продажам",
        "marketer" => "Маркетолог",
        "lawyer" => "Юрист",
        "bank_clerk" => "Банковский служащий",
        "civil_servant" => "Госслужащий",
        "police_officer" => "Полицейский",
        "military" => "Военный",
        "builder" => "Строитель",
        "repairman" => "Мастер по ремонту",
        "factory_worker" => "Рабочий на заводе",
        "security_guard" => "Охранник",
        "cleaner" => "Уборщик",
        "hairdresser_beauty" => "Парикмахер",
        "artist_designer" => "Дизайнер",
        "journalist" => "Журналист",
        "entrepreneur" => "Предприниматель",
        "freelancer" => "Фрилансер",
        "farmer_agri" => "Фермер",
        "student" => "Студент",
        "unemployed" => "Безработный",
        "pensioner" => "Пенсионер",
        other => other,
    }
}

pub(crate) const CHANNEL: &str = "личный канал о городе";
pub(crate) const FAMILY: &str = "оставляет вечера для близких";
pub(crate) const CRAFT: &str = "после дела разбирает ошибки";
pub(crate) const QUIET: &str = "не берёт работу на дом";

use crate::{
    life,
    society::Phase,
    time::MIN_PER_DAY,
    world::{Business, World},
};
use serde_json::{Value, json};

/// A derived index of the last *settled* wage in the journal. Never a forecast.
/// Replaying old logs leaves their historic transfers untouched.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Payment {
    pub at: SimTime,
    pub company: Option<BusinessId>,
    pub net_minor: i64,
}

pub(crate) fn paid(w: &World, id: ResidentId, t: SimTime) -> bool {
    w.last_pay.get(&id).is_some_and(|p| {
        let (y, m, _) = p.at.ymd();
        let (yy, mm, _) = t.ymd();
        (y, m) == (yy, mm)
    })
}

pub(crate) fn job_field<'a>(w: &World, r: &'a Resident) -> &'a str {
    if let Some(firm) = r.employer.and_then(|id| w.businesses.get(&id)) {
        return match firm.archetype.as_str() {
            "software_startup" | "game_studio" | "ai_lab" => "coding",
            "manufacturing" | "repair_workshop" => "mechanics",
            "media_company" => "editing",
            "retail_shop" | "wholesale_trade" => "retail",
            "logistics" | "transport_service" => "logistics",
            "food_venue" | "hospitality" => "hospitality",
            "education" => "teaching",
            "agriculture" => "agriculture",
            "bank_fintech" => "finance",
            "construction" => "construction",
            _ => "teamwork",
        };
    }
    match (r.occupation.as_ref(), r.profession.as_deref()) {
        (None, Some("factory_worker")) => "mechanics",
        (None, Some("office_worker")) => "spreadsheets",
        _ => life::field(r),
    }
}

/// This is the only new remote contract. Do not infer telework from "online" in the
/// name of a store. A move still ends the old contract under the ordinary migration rules.
pub(crate) fn eligible(w: &World, r: &Resident, b: &Business, t: SimTime) -> bool {
    let remote = matches!(b.archetype.as_str(), "software_startup" | "game_studio")
        && matches!(job_field(w, r), "coding" | "testing" | "data");
    r.alive && r.age(t) >= 16 && life::available(r, t) && (r.city == b.city || remote)
}

fn skill_label(field: &str) -> &'static str {
    life::SUBJECTS
        .iter()
        .find(|s| s.0 == field)
        .map_or("Общая практика", |s| s.1)
}
fn habit(r: &Resident, s: &str) -> bool {
    r.portrait
        .as_ref()
        .is_some_and(|p| p.daily_life.habits.iter().any(|h| h == s))
}
pub(crate) fn protect_evenings(r: &Resident) -> bool {
    habit(r, QUIET) || habit(r, FAMILY)
}
fn channel(r: &Resident) -> bool {
    r.portrait
        .as_ref()
        .is_some_and(|p| p.daily_life.hobbies.iter().any(|h| h == CHANNEL))
}
fn orders_main(r: &Resident) -> bool {
    schedule(r) == Some(WorkSchedule::Freelance)
}
fn source(r: &Resident) -> &'static str {
    if r.employer.is_some() {
        return "Компания · 1-го числа";
    }
    if orders_main(r) {
        return "Заказчик · после приёмки";
    }
    if r.wage_minor <= 0 {
        return "Нет фиксированной выплаты";
    }
    match r.profession.as_deref() {
        Some("pensioner") => "Пенсия · 5-го числа",
        Some("student") => "Учебная выплата · 5-го числа",
        Some("freelancer" | "entrepreneur") => "Доход вне симуляции · 5-го числа",
        _ => "Внешний работодатель · 5-го числа",
    }
}
fn minutes_left(r: &Resident, t: SimTime) -> i64 {
    // 8 h sleep, 2 h household + meals, plus current care and study. A budget,
    // not start/end hours: a turn represents the following 24 h.
    (MIN_PER_DAY
        - 600
        - work_minutes(r, t)
        - if r.studying.is_some() && t.weekday() < 5 {
            150
        } else {
            0
        }
        - if r.children.is_empty() { 0 } else { 90 })
    .max(0)
}
fn willing(r: &Resident) -> &'static str {
    if habit(r, QUIET) {
        QUIET
    } else if habit(r, FAMILY) {
        FAMILY
    } else if habit(r, CRAFT) {
        CRAFT
    } else if r.traits.openness > 0.69 {
        "пробует новое"
    } else {
        "решает по обстоятельствам"
    }
}

pub fn details(w: &World, r: &Resident) -> Value {
    let key = job_field(w, r);
    let company = r.employer.and_then(|id| w.businesses.get(&id));
    let orders = w.society.view(w, r.id, w.now, false).orders;
    let jobs = orders
        .iter()
        .filter(|o| {
            o.deal.worker == r.id && matches!(o.deal.phase, Phase::Working | Phase::Delivered)
        })
        .count()
        + w.careers.working(r.id);
    let last = w.last_pay.get(&r.id).map(|p| {
        json!({
            "date":p.at.date_string(),"net_uah":p.net_minor as f64/100.,
            "company":p.company,
            "payer":p.company.and_then(|id|w.businesses.get(&id)).map(|b|b.name.as_str())
        })
    });
    let working = schedule(r).is_some();
    json!({
        "field":working.then_some(key), "skill":working.then(||skill_label(key)),
        "level":working.then(||life::effective(w,r,key,w.now)),
        "city":working.then(||company.map_or(&r.city,|b|&b.city)),
        "remote":company.is_some_and(|b| b.city!=r.city && matches!(b.archetype.as_str(),"software_startup"|"game_studio")),
        "schedule":schedule(r).map(WorkSchedule::label),"minutes_today":work_minutes(r,w.now),
        "source":source(r), "last_primary":last,
        "main_orders":if orders_main(r){jobs}else{0}, "side_orders":if orders_main(r){0}else{jobs},
        "motive":willing(r), "channel_hobby":channel(r),
    })
}

use crate::{
    judge::Judge,
    life::{Change, Choice, Entry},
    mind::DecisionContext,
};
use anyhow::Result;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Track {
    Shoot,
    Channel,
    Stage,
    Workshop,
}

impl Track {
    fn for_key(key: &str) -> Self {
        match key {
            "photo" | "dance" => Self::Shoot,
            "writing" | "video" | "journalism" => Self::Channel,
            "music" | "singing" | "acting" => Self::Stage,
            _ => Self::Workshop,
        }
    }
    fn steps(self, key: &str) -> (&'static str, &'static str, &'static str) {
        match (self, key) {
            (Self::Shoot, "dance") => (
                "Отработать проход и повороты",
                "Показ после отбора",
                "На показ выбрали другой состав",
            ),
            (Self::Shoot, _) => (
                "Сделать пробные кадры",
                "Съёмка после кастинга",
                "Кастинг не пройден",
            ),
            (Self::Channel, "video") => (
                "Подготовить фрагмент эфира",
                "Опубликовать заметку к эфиру",
                "Звук нужно перезаписать",
            ),
            (Self::Channel, _) => (
                "Собрать материал о районе",
                "Выпустить заметку в канале",
                "Материалу нужна ещё одна проверка",
            ),
            (Self::Stage, "acting") => (
                "Разобрать сцену",
                "Сыграть сцену перед зрителями",
                "На этот раз роль не досталась",
            ),
            (Self::Stage, _) => (
                "Провести репетицию",
                "Выступить на открытой сцене",
                "В программе не нашлось места",
            ),
            (Self::Workshop, "mechanics" | "electronics" | "testing") => (
                "Отработать контроль качества",
                "Проверить образец повторно",
                "Есть расхождение, нужна перепроверка",
            ),
            (Self::Workshop, _) => (
                "Попробовать новый приём",
                "Сверить результат с образцом",
                "Способ пока не подошёл",
            ),
        }
    }
}

pub const PREPARE: &str = "Подготовка";
pub const RESULT: &str = "Результат";
pub const REFUSAL: &str = "Отказ или доработка";
pub const HOBBY_PREPARE: &str = "Для себя: подготовка";
pub const HOBBY_RESULT: &str = "Для себя: результат";
pub const HOBBY_REFUSAL: &str = "Для себя: доработка";

fn prepared(w: &World, r: &Resident, key: &str, hobby: bool, t: SimTime) -> bool {
    let stages = if hobby {
        [HOBBY_PREPARE, HOBBY_RESULT, HOBBY_REFUSAL]
    } else {
        [PREPARE, RESULT, REFUSAL]
    };
    w.paths
        .get(&r.id)
        .and_then(|p| {
            p.history
                .iter()
                .rev()
                .find(|e| e.subject == key && stages.contains(&e.activity.as_str()))
        })
        .is_some_and(|e| {
            e.activity == stages[0]
                && e.at < t
                && e.at >= t.plus_days(-42)
                && (hobby || r.job_since.is_none_or(|start| e.at >= start))
        })
}

fn network(w: &World, r: &Resident, t: SimTime) -> usize {
    r.relations
        .iter()
        .filter(|(id, trust)| {
            **trust > 0.05
                && **id != r.id
                && w.residents.get(id).is_some_and(|other| {
                    other.city == r.city
                        && other.away_now(t).is_none()
                        && other.age(t) >= 18
                        && life::available(other, t)
                })
        })
        .take(3)
        .count()
}

pub(crate) fn context(w: &World, r: &Resident, t: SimTime) -> Option<String> {
    if r.age(t) < 18 || r.real {
        return None;
    }
    let work = schedule(r).is_some();
    let hobby = channel(r);
    if !work && !hobby {
        return None;
    }
    let key = if work { job_field(w, r) } else { "writing" };
    let (prep, attempt, _) = Track::for_key(key).steps(key);
    let step = if prepared(w, r, key, !work, t) {
        attempt
    } else {
        prep
    };
    let site = r
        .employer
        .and_then(|id| w.businesses.get(&id))
        .map_or(&r.city, |b| &b.city);
    let mut s = format!(
        "Занятость: {} ({} мин сегодня); место: {site}; {}. {}. {}{}: {:.0}/100. После быта и сна до {} мин до других дел. Местных контактов (до 3): {}. Вариант: {step}. Можно отказаться, потренироваться или отдохнуть.",
        schedule(r).map_or("нет смены", WorkSchedule::label),
        work_minutes(r, t),
        source(r),
        willing(r),
        if work { "Навык: " } else { "Хобби: " },
        skill_label(key),
        life::effective(w, r, key, t),
        minutes_left(r, t),
        network(w, r, t)
    );
    if hobby {
        s.push_str(" Личный канал о городе — хобби, не оклад.");
    }
    if hobby || Track::for_key(key) == Track::Channel {
        s.push_str(" Публикация через Post.");
    }
    if orders_main(r) {
        s.push_str(" Заказ оплачивается только после приёмки.");
    }
    if matches!(Track::for_key(key), Track::Shoot | Track::Stage) {
        s.push_str(" Для выезда нужен проездной или деньги на дорогу.");
    }
    Some(s)
}

fn slot_open(w: &World, r: &Resident, start: SimTime, t: SimTime) -> bool {
    if r.real
        || r.age(start) < 18
        || !life::available(r, t)
        || r.body.energy < 28.
        || !r.body.energy.is_finite()
        || t < start
        || t.0 - start.0 + 90 > minutes_left(r, start)
        || r.away_now(t).is_some()
    {
        return false;
    }
    if w.paths.get(&r.id).is_some_and(|p| {
        p.pending.is_some()
            || p.fatigue > 78.
            || p.last_session
                .is_some_and(|last| t.0 - last.0 < MIN_PER_DAY)
            || p.booking
                .as_ref()
                .is_some_and(|b| b.when >= t && b.when < t.plus_minutes(90))
    }) {
        return false;
    }
    true
}

fn publication(r: &Resident, key: &str, t: SimTime, judge: &Judge<'_>) -> Primitive {
    let city = judge
        .pack
        .city(&r.city)
        .map_or("Мой город", |c| c.name.as_str());
    let series = if key == "video" {
        "Заметки к эфиру"
    } else {
        "Дневник района"
    };
    let questions = [
        "Какой двор стоит показать тому, кто впервые здесь?",
        "Какие звуки напоминают вам о доме?",
        "Куда можно дойти за десять минут от вашей остановки?",
        "Что в нашей библиотеке хотелось бы увидеть по вечерам?",
        "Какой районный маршрут удобнее пройти пешком?",
        "Где вы обычно встречаетесь с соседями?",
        "Какая местная вывеска запомнилась с детства?",
        "Где летом не хватает тени?",
    ];
    let q = questions[(t.0.div_euclid(7 * MIN_PER_DAY) + i64::from(r.id))
        .rem_euclid(questions.len() as i64) as usize];
    Primitive::Post {
        text: format!("{series} · {city} · {}. {q}", t.date_string()),
        topic: "the city".into(),
    }
}

/// A rehearsed set can become a real small event rather than an anonymous
/// audition. No observed guest, no claimed audience. HostEvent owns prices,
/// attendance, and ties. A local rehearsal room needs no travel estimate.
fn stage_guest(w: &World, r: &Resident, start: SimTime, t: SimTime) -> Option<ResidentId> {
    if r.cash_minor < 10_000 || t.0 - start.0 + 300 > minutes_left(r, start) {
        return None;
    }
    let free = |id| {
        w.paths.get(&id).is_none_or(|p| {
            p.pending.is_none()
                && p.booking
                    .as_ref()
                    .is_none_or(|b| b.when < t || b.when >= t.plus_minutes(300))
        })
    };
    if !free(r.id) {
        return None;
    }
    r.relations.iter().find_map(|(id, trust)| {
        let g = w.residents.get(id)?;
        (*trust > 0.05
            && *id != r.id
            && free(*id)
            && !g.real
            && g.city == r.city
            && g.away_now(t).is_none()
            && g.age(t) >= 18
            && life::available(g, t)
            && g.body.energy >= 28.
            && minutes_left(g, t) >= 300
            && w.paths
                .get(id)
                .and_then(|p| p.last_session)
                .is_none_or(|last| t.0 - last.0 >= MIN_PER_DAY))
        .then_some(*id)
    })
}

/// One optional slot after explicit plans. Practice always goes through life::resolve
/// (90 min and energy); posting uses the ordinary judge including its daily limit.
/// A refusal is a *completed attempt*, not a rejected engine command.
pub(crate) fn routine(
    w: &World,
    r: &Resident,
    start: SimTime,
    t: SimTime,
    judge: &Judge<'_>,
    decision: &DecisionContext,
    due_costs: impl FnOnce() -> i64,
) -> Result<Option<(String, ResolvedAction)>> {
    let main = r.occupation.is_some()
        || r.employer.is_some()
        || matches!(
            r.profession.as_deref(),
            Some("factory_worker" | "cashier" | "office_worker")
        );
    if !slot_open(w, r, start, t) {
        return Ok(None);
    }
    let mode = careers::mode(judge.store)?;
    let main = main || mode != careers::Mode::Off && r.profession.as_deref() == Some("journalist");
    if let Some(step) = careers::tick(w, r, t, mode) {
        let charge = step.1.cash_delta_for(r.id);
        if charge >= 0 || r.cash_minor.saturating_add(charge) >= due_costs() {
            return Ok(Some(step));
        }
    }
    let interest_key = if mode == careers::Mode::Off {
        channel(r).then_some("writing")
    } else {
        careers::hobby(r)
    };
    if !main && interest_key.is_none() {
        return Ok(None);
    }
    let mut rng = Rng::keyed(w.seed, &[0x44A57, r.id.into(), start.0 as u64]);
    let hobby = interest_key.is_some() && (!main || rng.chance(0.66));
    let key = if hobby {
        interest_key.unwrap()
    } else {
        job_field(w, r)
    };
    if !life::SUBJECTS.iter().any(|s| s.0 == key) {
        return Ok(None);
    }
    let quiet = habit(r, QUIET) && !hobby;
    let interest = if quiet {
        0.07
    } else if habit(r, FAMILY) {
        0.28
    } else if habit(r, CRAFT) || hobby {
        0.85
    } else {
        0.41 + 0.35 * r.traits.openness as f64
    };
    if !rng.chance(interest) {
        return Ok(None);
    }
    let track = Track::for_key(key);
    let (prep, attempt, refusal) = if hobby && key == "photo" && careers::city_photography(r) {
        (
            "Найти ракурс для городской серии",
            "Снять городской пейзаж",
            "Кадры смазаны, нужна пересъёмка",
        )
    } else {
        track.steps(key)
    };
    let ready = prepared(w, r, key, hobby, t);
    let skill = life::effective(w, r, key, t);
    if !skill.is_finite() {
        return Ok(None);
    }
    let score = 0.14
        + 0.0065 * f64::from(skill)
        + 0.055 * network(w, r, t) as f64
        + 0.10 * f64::from(r.traits.conscientiousness);
    if ready
        && track == Track::Stage
        && let Some(guest) = stage_guest(w, r, start, t)
    {
        let intent = "Устроить камерное выступление";
        let performance = Primitive::HostEvent {
            event: "камерное выступление".into(),
            guests: vec![guest],
            budget_uah: 100.0,
        };
        let mut actions = judge.resolve(w, r.id, intent, &[performance], t, decision)?;
        let Some(mut a) = actions.pop() else {
            return Ok(None);
        };
        if a.ok {
            let heard = a
                .effects
                .iter()
                .any(|(id, d)| *id == guest && matches!(d,Delta::Relation{with,..} if *with==r.id));
            let note = if heard {
                "Выступление состоялось · знакомый пришёл"
            } else {
                "Гость не пришёл · выступление не состоялось"
            };
            a.effects.push((
                r.id,
                life::delta(Change::Session {
                    entry: Entry {
                        at: t,
                        activity: match (hobby, heard) {
                            (true, true) => HOBBY_RESULT,
                            (true, false) => HOBBY_REFUSAL,
                            (false, true) => RESULT,
                            (false, false) => REFUSAL,
                        }
                        .into(),
                        subject: key.into(),
                        minutes: a.minutes,
                        note: note.into(),
                        change: 0.,
                    },
                    skill: None,
                    strain: 3.,
                    social: if heard { 3. } else { 0. },
                }),
            ));
            if heard {
                a.effects.push((guest, life::delta(Change::Busy)));
            }
            a.note = format!("{note} · аренда зала 100 ₴");
        }
        return Ok(Some((intent.into(), a)));
    }
    // An in-person attempt needs travel money. A transit pass in the inventory covers it.
    let local = ready && matches!(track, Track::Shoot | Track::Stage);
    let fare = if local && !r.has_active("transit_pass_month", t) {
        // Explicit two-trip estimate: 1/20 of a monthly pass, fallback 16 UAH.
        (judge
            .pack
            .city_catalog
            .get(&r.city)
            .and_then(|c| c.prices.get("transit_pass_month"))
            .map_or(16., |p| p.uah / 20.)
            * 100.)
            .round() as i64
    } else {
        0
    };
    let short = fare > 0 && r.cash_minor < fare;
    let ok = ready && !short && rng.chance(score.clamp(0.10, 0.89));
    let status = match (hobby, ready, ok) {
        (false, false, _) => PREPARE,
        (false, true, true) => RESULT,
        (false, true, false) => REFUSAL,
        (true, false, _) => HOBBY_PREPARE,
        (true, true, true) => HOBBY_RESULT,
        (true, true, false) => HOBBY_REFUSAL,
    };
    let intent = if ready { attempt } else { prep };
    if ok && track == Track::Channel {
        let post = publication(r, key, t, judge);
        let mut actions = judge.resolve(w, r.id, intent, &[post], t, decision)?;
        let Some(mut a) = actions.pop() else {
            return Ok(None);
        };
        if a.ok
            && a.effects
                .iter()
                .any(|(_, d)| matches!(d, Delta::Post { .. }))
        {
            let note = format!("{} · заметка опубликована", skill_label(key));
            a.effects.push((
                r.id,
                life::delta(Change::Session {
                    entry: Entry {
                        at: t,
                        activity: status.into(),
                        subject: key.into(),
                        minutes: a.minutes,
                        note,
                        change: 0.,
                    },
                    skill: None,
                    strain: 0.,
                    social: 0.,
                }),
            ));
        }
        return Ok(Some((intent.into(), a)));
    }
    let choice = Choice {
        activity: "practice".into(),
        subject: key.into(),
        ..Default::default()
    };
    let mut a = ResolvedAction::new(choice.primitive());
    life::resolve(w, r, t, r.cash_minor, &choice, &mut a);
    if !a.ok {
        return Ok(None);
    }
    let action = if !ready {
        prep
    } else if short {
        "Не хватило на дорогу, ещё одна тренировка дома"
    } else if ok {
        attempt
    } else {
        refusal
    };
    let cost = if short { 0 } else { fare };
    let mut note = format!("{status} · {}: {action}", skill_label(key));
    if cost > 0 {
        a.effects.push((r.id, Delta::Cash { amount: -cost }));
        note.push_str(&format!(" · проезд {:.2} ₴", cost as f64 / 100.));
    }
    if ready {
        a.effects.push((
            r.id,
            Delta::Stat {
                stat: Stat::Mood,
                d: if ok { 1. } else { -1. },
            },
        ));
        a.effects
            .push((r.id, Delta::Remember { text: note.clone() }));
    }
    // Learning and acceptance are independent: an unsuccessful audition can improve
    // a skill. Never append a second, seemingly contradictory verdict to the result.
    a.note.clone_from(&note);
    for (_, d) in &mut a.effects {
        if let Delta::Life { record } = d
            && let Change::Session { entry, .. } = record.as_mut()
        {
            entry.activity = status.into();
            let progress = if entry.change.abs() < 0.005 {
                "Навык без изменений".into()
            } else {
                format!("Изменение навыка: {:+.2}", entry.change)
            };
            a.note = format!("{note}. {progress}");
            entry.note = a.note.clone();
        }
    }
    Ok(Some((intent.into(), a)))
}

#[cfg(test)]
mod tests;
