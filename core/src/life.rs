//! A sparse, event-sourced personal history. A source teaches ideas. Only application
//! builds fluency. Neither path changes the intelligence in a resident's portrait.
use crate::{
    model::*,
    rng::{Rng, fnv1a},
    time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime},
    world::{Resident, World},
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;

pub const SUBJECTS: &[(&str, &str, &str)] = &[
    ("sales", "Продажи", "Бизнес"),
    ("marketing", "Маркетинг", "Бизнес"),
    ("negotiation", "Переговоры", "Бизнес"),
    ("strategy", "Стратегия", "Бизнес"),
    ("management", "Управление командой", "Бизнес"),
    ("hiring", "Подбор людей", "Бизнес"),
    ("operations", "Операционная работа", "Бизнес"),
    ("pricing", "Ценообразование", "Бизнес"),
    ("procurement", "Закупки", "Бизнес"),
    ("service", "Клиентский сервис", "Бизнес"),
    ("research", "Исследование рынка", "Бизнес"),
    ("product", "Разработка продукта", "Бизнес"),
    ("pitch", "Презентация идей", "Бизнес"),
    ("branding", "Брендинг", "Бизнес"),
    ("logistics", "Логистика", "Бизнес"),
    ("projects", "Ведение проектов", "Бизнес"),
    ("finance", "Личный бюджет", "Финансы"),
    ("accounting", "Бухгалтерия", "Финансы"),
    ("investment", "Инвестиции", "Финансы"),
    ("risk", "Оценка рисков", "Финансы"),
    ("taxes", "Налоги", "Финансы"),
    ("contracts", "Договоры", "Финансы"),
    ("credit", "Кредиты", "Финансы"),
    ("audit", "Аудит", "Финансы"),
    ("listening", "Умение слушать", "Общение"),
    ("empathy", "Эмпатия", "Общение"),
    ("speaking", "Публичные выступления", "Общение"),
    ("conflict", "Разрешение конфликтов", "Общение"),
    ("teamwork", "Командная работа", "Общение"),
    ("mentoring", "Наставничество", "Общение"),
    ("networking", "Знакомства", "Общение"),
    ("boundaries", "Личные границы", "Общение"),
    ("parenting", "Воспитание детей", "Общение"),
    ("relationships", "Отношения", "Общение"),
    ("logic", "Логика", "Мышление"),
    ("statistics", "Статистика", "Мышление"),
    ("planning", "Планирование", "Мышление"),
    ("focus", "Концентрация", "Мышление"),
    ("memory", "Запоминание", "Мышление"),
    ("reading", "Работа с текстом", "Мышление"),
    ("evidence", "Проверка фактов", "Мышление"),
    ("decisions", "Выбор решений", "Мышление"),
    ("learning", "Самообучение", "Мышление"),
    ("language", "Изучение языков", "Мышление"),
    ("coding", "Программирование", "Технологии"),
    ("data", "Анализ данных", "Технологии"),
    ("testing", "Тестирование", "Технологии"),
    ("design", "Интерфейсы", "Технологии"),
    ("automation", "Автоматизация", "Технологии"),
    ("electronics", "Электроника", "Технологии"),
    ("engineering", "Инженерия", "Технологии"),
    ("modeling", "3D-моделирование", "Технологии"),
    ("spreadsheets", "Электронные таблицы", "Технологии"),
    ("architecture", "Архитектура", "Технологии"),
    ("writing", "Письмо", "Творчество"),
    ("editing", "Редактура", "Творчество"),
    ("drawing", "Рисунок", "Творчество"),
    ("music", "Музыка", "Творчество"),
    ("singing", "Вокал", "Творчество"),
    ("photo", "Фотография", "Творчество"),
    ("video", "Видеомонтаж", "Творчество"),
    ("acting", "Сценическая игра", "Творчество"),
    ("story", "Сюжет", "Творчество"),
    ("craft", "Рукоделие", "Творчество"),
    ("cooking", "Кулинария", "Быт"),
    ("cleaning", "Уход за домом", "Быт"),
    ("repair", "Ремонт", "Быт"),
    ("gardening", "Садоводство", "Быт"),
    ("shopping", "Выбор товаров", "Быт"),
    ("sewing", "Шитьё", "Быт"),
    ("driving", "Вождение", "Быт"),
    ("navigation", "Ориентирование", "Быт"),
    ("care", "Уход за близкими", "Быт"),
    ("nutrition", "Питание", "Быт"),
    ("fitness", "Тренировки", "Тело и отдых"),
    ("running", "Бег", "Тело и отдых"),
    ("dance", "Танцы", "Тело и отдых"),
    ("swimming", "Плавание", "Тело и отдых"),
    ("balance", "Координация", "Тело и отдых"),
    ("recovery", "Восстановление", "Тело и отдых"),
    ("resilience", "Саморегуляция", "Тело и отдых"),
    ("hiking", "Туризм", "Тело и отдых"),
    ("teaching", "Преподавание", "Профессии"),
    ("medicine", "Медицина", "Профессии"),
    ("construction", "Строительство", "Профессии"),
    ("mechanics", "Механика", "Профессии"),
    ("hospitality", "Гостеприимство", "Профессии"),
    ("retail", "Торговля", "Профессии"),
    ("agriculture", "Земледелие", "Профессии"),
    ("law", "Право", "Профессии"),
    ("journalism", "Журналистика", "Профессии"),
    ("transport", "Перевозки", "Профессии"),
];

fn topic(key: &str) -> Option<&'static str> {
    SUBJECTS.iter().find(|s| s.0 == key).map(|s| s.1)
}
pub fn field(r: &Resident) -> &str {
    r.occupation.as_ref().map_or_else(
        || profession_field(r.profession.as_deref().unwrap_or("")),
        |job| job.field.as_str(),
    )
}
pub fn profession_field(job: &str) -> &'static str {
    for (part, key) in [
        ("shop_assistant", "retail"),
        ("developer", "coding"),
        ("engineer", "engineering"),
        ("teacher", "teaching"),
        ("doctor", "medicine"),
        ("nurse", "medicine"),
        ("market", "marketing"),
        ("sales", "sales"),
        ("cashier", "retail"),
        ("law", "law"),
        ("driver", "driving"),
        ("manager", "management"),
        ("cook", "cooking"),
        ("account", "accounting"),
        ("wait", "hospitality"),
        ("designer", "design"),
        ("mechanic", "mechanics"),
        ("builder", "construction"),
        ("journal", "journalism"),
    ] {
        if job.contains(part) {
            return key;
        }
    }
    if job.is_empty() {
        "planning"
    } else {
        "teamwork"
    }
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Skill {
    pub theory: f32,
    pub practice: f32,
    pub error: f32,
    pub minutes: u32,
    pub attempts: u32,
    pub at: SimTime,
    #[serde(default)]
    pub cases: u32,
    pub source: u32,
    pub part: u32,
    pub last_format: String,
    pub last_title: String,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub paused: BTreeMap<String, (u32, u32, String)>,
}
impl Skill {
    fn current(mut self, now: SimTime) -> Self {
        let days = ((now.0 - self.at.0) / MIN_PER_DAY - 14).max(0) as f32;
        self.theory *= libm::expf(-days / (150. + (self.attempts.min(100) as f32) * 5.));
        self.practice *= libm::expf(-days / 1500.);
        self
    }
    fn level(&self) -> f32 {
        // Knowledge without experience lends at most a small head start.
        (0.76 * self.practice + 0.24 * self.theory.min(15. + self.practice * 1.3) - self.error)
            .clamp(0., 100.)
    }
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Bond {
    pub trust: f32,
    pub affection: f32,
    pub respect: f32,
    pub hurt: f32,
    pub meetings: u32,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Booking {
    pub host: u32,
    pub guest: u32,
    pub when: SimTime,
    pub place: String,
}
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Choice {
    pub activity: String,
    #[serde(default)]
    pub subject: String,
    #[serde(default)]
    pub who: u32,
    #[serde(default)]
    pub text: String,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Entry {
    pub at: SimTime,
    pub activity: String,
    pub subject: String,
    pub note: String,
    pub change: f32,
    pub minutes: i64,
}
#[derive(Clone, Debug, Default, Serialize)]
pub struct Path {
    pub skills: BTreeMap<String, Skill>,
    pub ties: BTreeMap<u32, Bond>,
    pub fatigue: f32,
    pub company: f32,
    pub warmth: f32,
    pub ambition: f32,
    pub habits: BTreeMap<String, f32>,
    pub history: Vec<Entry>,
    pub years: BTreeMap<i32, [f32; 4]>,
    pub booking: Option<Booking>,
    pub pending: Option<Choice>,
    pub last_player: Option<Entry>,
    pub study_model: bool,
    pub last_session: Option<SimTime>,
    pub last_week: Option<SimTime>,
    pub days: Vec<(SimTime, String)>,
    pub library: u32,
    pub course_until: Option<SimTime>,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "change", rename_all = "snake_case")]
pub enum Change {
    StudyModel {
        enabled: bool,
    },
    Busy,
    Turn {
        choice: Option<Choice>,
    },
    Played {
        entry: Entry,
    },
    Access {
        course: bool,
    },
    Session {
        entry: Entry,
        skill: Option<Skill>,
        strain: f32,
        social: f32,
    },
    Week {
        days: Vec<(SimTime, String)>,
        strain: f32,
        social: f32,
        drive: f32,
        warmth: f32,
    },
    Calendar {
        booking: Option<Booking>,
        other: u32,
        note: String,
        attended: bool,
        failed: bool,
    },
    Tie {
        other: u32,
        trust: f32,
        affection: f32,
        respect: f32,
        hurt: f32,
    },
}
fn limit(v: f32) -> f32 {
    v.clamp(0., 100.)
}
impl Path {
    fn log(&mut self, e: Entry) {
        if self.history.len() >= 32 {
            self.history.remove(0);
        }
        self.history.push(e)
    }
    pub fn apply(&mut self, t: SimTime, change: &Change) {
        match change {
            Change::StudyModel { enabled } => self.study_model = *enabled,
            Change::Busy => self.last_session = Some(t),
            Change::Played { entry } => {
                self.pending = None;
                self.last_player = Some(entry.clone());
            }
            Change::Turn { choice } => self.pending = choice.clone(),
            Change::Access { course } => {
                if *course {
                    self.course_until = Some(t.plus_days(30))
                } else {
                    self.library += 1
                }
            }
            Change::Session {
                entry,
                skill,
                strain,
                social,
            } => {
                self.fatigue = limit(self.fatigue + strain);
                self.company = limit(self.company - social);
                if let Some(x) = skill {
                    self.skills.insert(entry.subject.clone(), x.clone());
                }
                let h = self.habits.entry(entry.activity.clone()).or_default();
                *h = (*h + 0.28).min(1.);
                if !matches!(entry.activity.as_str(), "work" | "experience") {
                    self.last_session = Some(t);
                }
                self.log(entry.clone());
            }
            Change::Week {
                days,
                strain,
                social,
                drive,
                warmth,
            } => {
                self.days = days.clone();
                self.last_week = Some(t);
                self.fatigue = limit(self.fatigue + strain);
                self.company = limit(self.company + social);
                self.warmth = limit(self.warmth + warmth);
                self.ambition = (self.ambition + drive).clamp(-30., 30.);
                for h in self.habits.values_mut() {
                    *h *= 0.86
                }
                self.years.insert(
                    t.ymd().0,
                    [self.fatigue, self.company, self.warmth, self.ambition],
                );
            }
            Change::Calendar {
                booking,
                other,
                note,
                attended,
                failed,
            } => {
                self.booking = booking.clone();
                let tie = self.ties.entry(*other).or_default();
                if *attended {
                    tie.meetings += 1;
                    self.company = limit(self.company - 26.)
                }
                self.log(Entry {
                    at: t,
                    activity: if *attended {
                        "meeting"
                    } else if *failed {
                        "missed"
                    } else {
                        "invite"
                    }
                    .into(),
                    subject: String::new(),
                    note: note.clone(),
                    minutes: if *attended { 90 } else { 0 },
                    change: 0.,
                });
            }
            Change::Tie {
                other,
                trust,
                affection,
                respect,
                hurt,
            } => {
                let b = self.ties.entry(*other).or_default();
                b.trust = (b.trust + trust).clamp(-1., 1.);
                b.affection = (b.affection + affection).clamp(-1., 1.);
                b.respect = (b.respect + respect).clamp(-1., 1.);
                b.hurt = (b.hurt + hurt).clamp(0., 1.);
            }
        }
    }
}
pub fn delta(change: Change) -> Delta {
    Delta::Life {
        record: Box::new(change),
    }
}
fn stat(stat: Stat, d: f32) -> Delta {
    Delta::Stat { stat, d }
}
pub(crate) fn skill(w: &World, id: u32, key: &str, t: SimTime) -> Skill {
    w.paths
        .get(&id)
        .and_then(|p| p.skills.get(key))
        .cloned()
        .unwrap_or_default()
        .current(t)
}
pub fn effective(w: &World, r: &Resident, key: &str, t: SimTime) -> f32 {
    let s = skill(w, r.id, key, t);
    limit(r.skill + (100. - r.skill) * s.level() / 125. - s.error * 0.7)
}
fn rng_for(w: &World, r: &Resident, salt: u64) -> Rng {
    Rng::keyed(w.seed, &[r.id as u64, 0x11FE, salt])
}
fn style(w: &World, r: &Resident) -> usize {
    let tr = r.traits;
    let weights = [
        tr.extraversion,
        tr.conscientiousness,
        tr.openness,
        1. - tr.extraversion,
        tr.agreeableness,
        1. - tr.conscientiousness,
    ];
    let mut rng = rng_for(w, r, 0);
    weights
        .iter()
        .enumerate()
        .map(|(i, v)| (i, *v + 0.52 * rng.f64() as f32))
        .max_by(|a, b| a.1.total_cmp(&b.1))
        .unwrap()
        .0
}
const STYLES: [&str; 6] = [
    "Душа компании",
    "Карьерист",
    "Исследователь",
    "Домосед",
    "Опора друзей",
    "Искатель впечатлений",
];
fn need(w: &World, r: &Resident) -> f32 {
    let v = rng_for(w, r, 1).f64() as f32;
    if v < 0.17 { 0. } else { v }
}
pub fn available(r: &Resident, t: SimTime) -> bool {
    r.alive && r.age(t) >= 14 && !r.deployed && !r.jail_until.is_some_and(|u| u > t)
}
fn together(a: &Resident, b: &Resident, t: SimTime) -> bool {
    a.id != b.id
        && [a, b].iter().all(|r| available(r, t))
        && a.away_now(t).unwrap_or(&a.city) == b.away_now(t).unwrap_or(&b.city)
}
pub fn willingness(w: &World, a: &Resident, b: &Resident, t: SimTime) -> bool {
    if !together(a, b, t)
        || [a, b].iter().any(|r| r.real || r.age(t) < 18)
        || a.partner != Some(b.id)
        || b.partner != Some(a.id)
    {
        return false;
    }
    [(a, b), (b, a)].iter().all(|(r, o)| {
        let sentiment = r.relations.get(&o.id).copied().unwrap_or_default();
        let stress = w.paths.get(&r.id).map_or(0., |p| p.fatigue);
        let desire = need(w, r);
        desire > 0.
            && sentiment > 0.
            && r.body.energy > 20.
            && r.body.mood > 22.
            && rng_for(w, r, t.0 as u64 ^ 0xBB).chance(
                (0.56 + 0.34 * desire + 0.2 * sentiment - 0.004 * stress).clamp(0., 1.) as f64,
            )
    })
}

// One material per format and subject stays open until finished. Its quality and
// difficulty are properties of the edition, shared even by readers with different traits.
fn lesson(
    w: &World,
    r: &Resident,
    t: SimTime,
    key: &str,
    format: &str,
    minutes: i64,
) -> (Skill, f32, String) {
    let mut x = skill(w, r.id, key, t);
    let before = x.level();
    let path = w.paths.get(&r.id);
    let fatigue = path.map_or(0., |p| p.fatigue);
    let mut rng = rng_for(w, r, t.0 as u64 ^ fnv1a(key.as_bytes()));
    let tr = r.traits;
    let rested = (0.32 * r.body.energy + 0.22 * r.body.health + 0.18 * r.body.mood + 28.
        - 0.56 * fatigue)
        / 100.;
    let focus = (rested * (0.65 + 0.3 * tr.conscientiousness + 0.2 * tr.openness)
        + 0.18 * rng.normal() as f32)
        .clamp(0., 1.2);
    let hours = (minutes as f32 / 60.).min(2.5);
    let days = (t.0 - x.at.0) as f32 / MIN_PER_DAY as f32;
    let spacing = if x.minutes == 0 {
        1.
    } else if days < 1. {
        0.12
    } else if days < 3. {
        0.65
    } else if days < 16. {
        1.15
    } else {
        1.
    };
    let effort = focus * spacing * hours;
    let related = SUBJECTS.iter().find(|s| s.0 == key).map(|s| s.2);
    let transfer = path.map_or(0., |p| {
        p.skills
            .iter()
            .filter(|(k, _)| {
                k.as_str() != key
                    && SUBJECTS
                        .iter()
                        .any(|s| s.0 == k.as_str() && Some(s.2) == related)
            })
            .map(|(_, s)| s.clone().current(t).level())
            .fold(0., f32::max)
    });
    let title = topic(key).unwrap_or_default();
    let note;
    if matches!(format, "book" | "course" | "video" | "conference") {
        if x.last_format != format {
            if !x.last_format.is_empty() {
                x.paused.insert(
                    x.last_format.clone(),
                    (x.source, x.part, x.last_title.clone()),
                );
            }
            (x.source, x.part, x.last_title) = x.paused.remove(format).unwrap_or_default();
        }
        let total = match format {
            "book" => 4,
            "course" => 6,
            _ => 1,
        };
        let mut edition = Rng::keyed(
            w.seed,
            &[
                fnv1a(key.as_bytes()),
                fnv1a(format.as_bytes()),
                x.source as u64,
                0xED,
            ],
        );
        let difficulty = edition.f64() as f32 * 85.;
        let quality = edition.f64() as f32;
        let subtitle = [
            "Первые шаги",
            "Сложные случаи",
            "Короткий путь",
            "Работа над ошибками",
            "Изнутри",
            "Новые правила",
        ][edition.next_u64() as usize % 6];
        x.last_title = format!("{title}. {subtitle} · №{}", x.source + 1);
        x.part += 1;
        let gap = difficulty - (x.theory * 0.55 + x.practice * 0.45 + transfer * 0.12);
        let thinking = skill(w, r.id, "evidence", t).level() / 100.;
        let reason = if focus < 0.28 {
            "не хватило сил сосредоточиться"
        } else if gap > 46. + 12. * tr.openness {
            "не хватило базы"
        } else if gap < -24. {
            "всё уже знакомо"
        } else if quality < 0.19 {
            if rng.chance((0.15 + 0.35 * tr.openness + thinking * 0.4) as f64) {
                "заметил противоречие и отложил совет"
            } else {
                x.error = (x.error + effort * 1.2).min(16.);
                x.theory = limit(x.theory - effort);
                "сомнительный совет принят за факт"
            }
        } else if quality < 0.32 {
            "много общих слов, нового мало"
        } else {
            let transfer = match format {
                "video" => 0.7,
                "course" => 1.3,
                "conference" => 1.1,
                _ => 1.,
            };
            x.theory = limit(
                x.theory
                    + effort
                        * transfer
                        * (2. + quality * 3.)
                        * (1. - x.theory / 100.)
                        * (1. - gap.abs() / 75.).max(0.1),
            );
            "появилась идея, нужно проверить на деле"
        };
        note = format!("«{}» · {}/{} · {reason}", x.last_title, x.part, total);
        x.last_format = format.into();
        if x.part >= total {
            x.part = 0;
            x.source += 1
        }
    } else {
        let feedback = matches!(format, "mentor" | "experience");
        let success = rng.chance(
            (0.26 + 0.38 * focus + 0.003 * x.theory + 0.002 * x.practice + 0.001 * transfer
                - 0.016 * x.error)
                .clamp(0.04, 0.96) as f64,
        );
        // Drills can build a foundation. Further growth needs independent work.
        // Even with repeated coaching, a novice cannot skip client-facing experience.
        if matches!(format, "work" | "experience") && focus >= 0.2 && (days >= 1. || x.minutes == 0)
        {
            x.cases = x.cases.saturating_add(1);
        }
        let ceiling = 40. + 60. * (1. - libm::expf(-(x.cases as f32) / 85.));
        let gain = (0.74 + 0.015 * x.theory + 0.004 * transfer)
            * (1. - x.practice / ceiling).max(0.)
            * effort;
        x.attempts += 1;
        let reason = if focus < 0.2 {
            "на автомате, без прогресса"
        } else if feedback && x.error > 0.01 {
            x.error = (x.error - effort * 3.).max(0.);
            x.practice = limit(x.practice + gain * 0.5);
            "разбор помог исправить ошибку"
        } else if success {
            x.practice = (x.practice + gain * if feedback { 1.2 } else { 1. }).min(ceiling);
            x.theory = limit(x.theory + effort * 0.45 * (1. - x.theory / 100.));
            "получилось применить на деле"
        } else if feedback || rng.chance((0.15 + 0.44 * tr.openness) as f64) {
            x.error = (x.error - effort).max(0.);
            x.theory = limit(x.theory + effort * 0.65 * (1. - x.theory / 100.));
            "не вышло, но стало понятнее почему"
        } else if x.error > 0.5 {
            x.error = (x.error + 0.5 * effort).min(16.);
            "закрепилась неудачная привычка"
        } else {
            "не получилось разобраться"
        };
        note = format!("{title} · {reason}");
    }
    x.at = t;
    x.minutes = x.minutes.saturating_add(minutes as u32);
    let change = x.level() - before;
    (x, change, note)
}

pub fn experience(
    w: &World,
    r: &Resident,
    t: SimTime,
    key: &str,
    format: &str,
    minutes: i64,
) -> Delta {
    let (x, change, note) = lesson(w, r, t, key, format, minutes);
    delta(Change::Session {
        entry: Entry {
            at: t,
            activity: format.into(),
            subject: key.into(),
            minutes,
            note,
            change,
        },
        skill: Some(x),
        strain: 0.,
        social: 0.,
    })
}

const ACTIVITIES: &[(&str, &str, i64, i64)] = &[
    ("book", "Почитать книгу", 75, 0),
    ("course", "Пройти урок курса", 90, 150),
    ("video", "Посмотреть лекцию", 45, 0),
    ("practice", "Попрактиковаться", 90, 0),
    ("mentor", "Разобрать с наставником", 90, 350),
    ("conference", "Сходить на конференцию", 210, 450),
    ("party", "Пойти на вечеринку", 240, 250),
    ("walk", "Прогуляться", 60, 0),
    ("series", "Посмотреть сериал", 95, 0),
    ("games", "Поиграть", 100, 0),
    ("phone", "Полистать ленту", 45, 0),
    ("chores", "Заняться домом", 75, 0),
    ("sleep", "Выспаться", 480, 0),
    ("sport", "Потренироваться", 60, 0),
    ("invite", "Позвать на встречу", 10, 0),
    ("message", "Написать сообщение", 5, 0),
    ("extra", "Взять подработку", 180, 0),
    ("job", "Искать работу", 120, 0),
    ("raise", "Попросить прибавку", 30, 0),
    ("date", "Предложить отношения", 30, 0),
];
fn learning(a: &str) -> bool {
    matches!(
        a,
        "book" | "course" | "video" | "practice" | "mentor" | "conference"
    )
}
fn priced(w: &World, r: &Resident, t: SimTime, k: &str, fee: i64) -> i64 {
    priced_at(w,r,t,k,fee,w.price_level)
}
fn priced_at(w: &World, r: &Resident, t: SimTime, k: &str, fee: i64, level:f64) -> i64 {
    if k == "course"
        && w.paths
            .get(&r.id)
            .is_some_and(|p| p.course_until.is_some_and(|until| until > t))
    {
        0
    } else {
        (fee as f64 * level.max(1.) * 100.).round() as i64
    }
}
impl Choice {
    pub fn primitive(&self) -> Primitive {
        match self.activity.as_str() {
            "message" => Primitive::Message {
                to: self.who,
                text: self.text.clone(),
            },
            "extra" => Primitive::SpendTime {
                activity: Activity::WorkExtra,
                minutes: 180,
            },
            "job" => Primitive::SpendTime {
                activity: Activity::JobSearch,
                minutes: 120,
            },
            "raise" => Primitive::AskRaise,
            "date" => Primitive::Date { who: self.who },
            _ => Primitive::Leisure {
                choice: self.clone(),
            },
        }
    }
    pub fn validate(&self, w: &World, r: &Resident, t: SimTime) -> Result<(), &'static str> {
        if !available(r, t) {
            return Err("Персонаж сейчас недоступен");
        }
        if !ACTIVITIES.iter().any(|a| a.0 == self.activity) {
            return Err("Неизвестное занятие");
        }
        if learning(&self.activity) && topic(&self.subject).is_none() {
            return Err("Выберите навык");
        }
        if self.text.chars().count() > 320 || self.subject.len() > 40 {
            return Err("Слишком длинный текст");
        }
        if self.activity == "message" && self.text.trim().is_empty() {
            return Err("Введите сообщение");
        }
        if matches!(self.activity.as_str(), "invite" | "message" | "date") {
            let b = w
                .residents
                .get(&self.who)
                .filter(|b| b.alive && b.id != r.id)
                .ok_or("Выберите собеседника")?;
            if self.activity == "invite" && !together(r, b, t) {
                return Err("Нужен свободный собеседник в том же городе");
            }
            if self.activity == "date" && [r, b].iter().any(|x| x.age(t) < 18 || x.real) {
                return Err("Только для вымышленных взрослых");
            }
        }
        Ok(())
    }
    pub fn label(&self) -> String {
        let label = ACTIVITIES
            .iter()
            .find(|a| a.0 == self.activity)
            .map_or("", |a| a.1);
        if learning(&self.activity) {
            format!("{label} · {}", topic(&self.subject).unwrap_or_default())
        } else {
            label.into()
        }
    }
}
pub fn resolve(w: &World, r: &Resident, t: SimTime, cash: i64, c: &Choice, a: &mut ResolvedAction) {
    if let Err(e) = c.validate(w, r, t) {
        a.note = e.into();
        return;
    }
    let path = w.paths.get(&r.id);
    if path.is_some_and(|p| {
        p.last_session
            .is_some_and(|last| t.0 - last.0 < MIN_PER_DAY)
    }) {
        a.note = "Свободное время уже занято".into();
        return;
    }
    let k = c.activity.as_str();
    let &(_, label, minutes, fee) = ACTIVITIES.iter().find(|a| a.0 == k).unwrap();
    let price = priced(w, r, t, k, fee);
    if price > 0 && cash < price {
        a.note = "Не хватает денег".into();
        return;
    }
    if k == "invite" {
        invite(w, r, &w.residents[&c.who], t, c, a);
        if a.ok {
            a.effects.push((r.id, delta(Change::Busy)));
        }
        return;
    }
    let mut rng = rng_for(w, r, t.0 as u64 ^ 0xD1);
    let repeat = path
        .and_then(|p| p.habits.get(k))
        .copied()
        .unwrap_or_default();
    let social = r.traits.extraversion;
    if path
        .and_then(|p| p.booking.as_ref())
        .is_some_and(|b| b.when >= t && b.when < t.plus_minutes(minutes))
    {
        a.note = "На это время назначена встреча".into();
        return;
    }
    let mut result = None;
    let mut key = "";
    let mut diff = 0.;
    let mut note = label.to_string();
    let (energy, mood, strain, company) = match k {
        "party" => {
            if rng.chance(0.12 + 0.27 * (1. - social) as f64) {
                note.push_str(" · неловкий вечер, ушёл раньше");
                (-9., -4., 4., 3.)
            } else {
                let guests = w.residents.values().filter(|b| {
                    together(r, b, t)
                        && b.age(t) >= 18
                        && r.age(t) >= 18
                        && b.body.energy > 25.
                        && !w
                            .paths
                            .get(&b.id)
                            .and_then(|p| p.booking.as_ref())
                            .is_some_and(|b| b.when >= t && b.when < t.plus_minutes(minutes))
                });
                let guest = guests
                    .filter(|b| rng.chance(0.04 + 0.20 * b.traits.extraversion as f64))
                    .next();
                if let Some(b) = guest {
                    note.push_str(&format!(" · знакомство с {}", b.name));
                    for (me, other) in [(r, b), (b, r)] {
                        let d = 0.02 + 0.04 * me.traits.extraversion;
                        a.effects
                            .push((me.id, Delta::Relation { with: other.id, d }));
                        a.effects
                            .push((me.id, tie(other.id, d / 2., d, d / 3., 0.)));
                    }
                    a.effects.push((
                        b.id,
                        Delta::Remember {
                            text: format!("Вечеринка · встреча с {}", r.name),
                        },
                    ));
                } else {
                    note.push_str(" · музыка до ночи")
                }
                (-16., 5. + 6. * social - 5. * repeat, 7., 24.)
            }
        }
        "walk" => (3., 3., -5., 1.),
        "series" => (4., 4. - 5. * repeat, -3., 0.),
        "games" => (-2., 5. - 6. * repeat, -2., 3.),
        "phone" => (-2., 2. - 6. * repeat, 3., 1.),
        "chores" => (-5., 1. + 2. * r.traits.conscientiousness, -2., 0.),
        "sleep" => (19., 2., -15., 0.),
        "sport" => {
            a.effects.push((r.id, stat(Stat::Fitness, 0.8)));
            (-7., 3., -5., 0.)
        }
        _ if learning(k) => {
            key = &c.subject;
            let (x, d, n) = lesson(w, r, t, key, k, minutes);
            result = Some(x);
            diff = d;
            note = n;
            (
                -minutes as f32 / 18.,
                if d > 0.01 { 2. } else { -0.8 },
                minutes as f32 / 23.,
                if k == "conference" {
                    14.
                } else if k == "mentor" {
                    5.
                } else {
                    0.
                },
            )
        }
        _ => {
            a.note = "Нужно отдельное действие".into();
            return;
        }
    };
    a.minutes = minutes;
    a.ok = true;
    a.note = note.clone();
    if price > 0 {
        a.effects.push((r.id, Delta::Cash { amount: -price }))
    }
    if let Some(sub) = match k {
        "party" => Some("networking"),
        "chores" => Some("cleaning"),
        "sport" => Some("fitness"),
        "walk" => Some("recovery"),
        _ => None,
    } {
        let (x, d, _) = lesson(w, r, t, sub, "practice", minutes.min(45));
        key = sub;
        result = Some(x);
        diff = d;
    }
    a.effects.extend(
        [
            stat(Stat::Energy, energy),
            stat(Stat::Mood, mood),
            delta(Change::Session {
                entry: Entry {
                    at: t,
                    activity: k.into(),
                    subject: key.into(),
                    minutes,
                    note,
                    change: diff,
                },
                skill: result,
                strain,
                social: company,
            }),
        ]
        .map(|d| (r.id, d)),
    );
}

fn tie(other: u32, trust: f32, affection: f32, respect: f32, hurt: f32) -> Delta {
    delta(Change::Tie {
        other,
        trust,
        affection,
        respect,
        hurt,
    })
}
fn invite(w: &World, r: &Resident, b: &Resident, t: SimTime, c: &Choice, a: &mut ResolvedAction) {
    if [r, b]
        .iter()
        .any(|x| w.paths.get(&x.id).is_some_and(|p| p.booking.is_some()))
    {
        a.note = "В календаре уже есть встреча".into();
        return;
    }
    let mut rng = rng_for(w, b, t.0 as u64 ^ r.id as u64);
    let opinion = b.relations.get(&r.id).copied().unwrap_or_default();
    let history = w
        .paths
        .get(&b.id)
        .and_then(|p| p.ties.get(&r.id))
        .cloned()
        .unwrap_or_default();
    let yes = 0.36 + 0.3 * b.traits.extraversion + opinion * 0.5 + history.trust * 0.25
        - history.hurt * 0.4
        + 0.002 * b.body.mood;
    let place: String = if c.text.trim().is_empty() {
        "прогулка".into()
    } else {
        c.text.trim().chars().take(80).collect()
    };
    let mut booking = None;
    let answer = if !rng.chance(yes.clamp(0.04, 0.96) as f64) {
        "В этот раз не получится".into()
    } else {
        let later = rng.chance(0.23) || b.body.energy < 30.;
        let when = SimTime(
            (t.0.div_euclid(MIN_PER_DAY) + if later { 4 } else { 2 }) * MIN_PER_DAY + 18 * 60,
        );
        let answer = format!(
            "{} · {} в 18:00",
            if later {
                "Давай чуть позже"
            } else {
                "Договорились"
            },
            when.date_string()
        );
        booking = Some(Booking {
            host: r.id,
            guest: b.id,
            when,
            place: place.clone(),
        });
        answer
    };
    a.ok = true;
    a.minutes = 10;
    a.note = format!("{} · {place} · {answer}", b.name);
    for (me, other) in [(r, b), (b, r)] {
        a.effects.push((
            me.id,
            delta(Change::Calendar {
                booking: booking.clone(),
                other: other.id,
                note: format!("{} · {place} · {answer}", other.name),
                attended: false,
                failed: false,
            }),
        ));
    }
    a.effects.push((
        r.id,
        Delta::Message {
            to: b.id,
            text: format!("Встретимся? {place}"),
        },
    ));
    a.effects.push((
        b.id,
        Delta::Message {
            to: r.id,
            text: answer,
        },
    ));
}
pub fn rendezvous(w: &World, id: u32, t: SimTime) -> Option<Vec<(u32, Delta)>> {
    let b = w.paths.get(&id)?.booking.as_ref()?;
    if b.when != t || b.host != id {
        return None;
    }
    let (r, o) = (&w.residents[&b.host], &w.residents[&b.guest]);
    let arrive = |x: &Resident| {
        available(x, t)
            && x.body.health > 14.
            && rng_for(w, x, t.0 as u64).chance(0.76 + 0.23 * x.traits.conscientiousness as f64)
    };
    let here = [arrive(r), arrive(o)];
    let met = here == [true, true] && together(r, o, t);
    let mut fx = vec![];
    for (i, (me, other)) in [(r, o), (o, r)].iter().enumerate() {
        let text = format!(
            "{} · {} · {}",
            other.name,
            b.place,
            if met {
                "встретились"
            } else if !here[i] {
                "не удалось прийти"
            } else if !here[1 - i] {
                "не дождался встречи"
            } else {
                "оказались в разных городах"
            }
        );
        fx.push((
            me.id,
            delta(Change::Calendar {
                booking: None,
                other: other.id,
                note: text.clone(),
                attended: met,
                failed: !met,
            }),
        ));
        if !me.alive {
            continue;
        }
        fx.push((me.id, Delta::Remember { text }));
        let d = if met {
            0.04 + 0.04 * me.traits.agreeableness
                + 0.0004 * skill(w, other.id, "listening", t).level()
        } else if here[i] && !here[1 - i] {
            -0.07
        } else {
            0.
        };
        fx.push((me.id, Delta::Relation { with: other.id, d }));
        fx.push((me.id, tie(other.id, d, d * 0.8, d * 0.4, -d)));
        fx.push((me.id, stat(Stat::Mood, d * 60.)));
        if met {
            fx.push((me.id, stat(Stat::Energy, -4.)));
            fx.push((me.id, experience(w, me, t, "listening", "experience", 45)));
        }
    }
    Some(fx)
}

// A cheap daily routine between weekly decisions. Only elapsed days are settled.
// The same keys are used when advancing one day at a time or several years at once.
pub fn week(w: &World, r: &Resident, t: SimTime) -> Vec<(u32, Delta)> {
    let empty = Path::default();
    let p = w.paths.get(&r.id).unwrap_or(&empty);
    let mut days = vec![];
    let mut social = 0.;
    let mut strain = 0.;
    let mut drive = 0.;
    let mut mood = 0.;
    let mut working = 0;
    let s = style(w, r);
    let start = p.last_week.unwrap_or(w.start).max(t.plus_days(-7));
    for offset in (1..=7).rev() {
        let day = t.plus_days(-offset);
        if day < start {
            continue;
        }
        let mut rng = rng_for(w, r, day.0 as u64 ^ 0xDA);
        let work_minutes = r.occupation.as_ref().map_or_else(
            || if day.weekday() < 5 && r.profession.is_some() { 480 } else { 0 },
            |job| job.schedule.minutes(day),
        );
        let work = work_minutes > 0;
        let study = r.studying.is_some() && day.weekday() < 5;
        let chores = !r.children.is_empty() && rng.chance(0.33);
        working += work_minutes;
        let busy = work_minutes + if study { 150 } else { 0 }
            + if chores { 90 } else { 0 };
        let rest = rng.chance((0.09 + p.fatigue as f64 * 0.006).min(0.8));
        let habit = if rest {
            "Сон"
        } else if rng.chance(0.42) {
            [
                "Компания",
                "Работа над целью",
                "Чтение",
                "Сериал",
                "Близкие",
                "Игры",
            ][s]
        } else if rng.chance(0.22) {
            "Прогулка"
        } else if rng.chance(0.38) {
            "Дом"
        } else {
            "Лента"
        };
        let (load, contact, amb, joy) = match habit {
            "Сон" => (-4., 0., 0., 0.4),
            "Компания" => (1., 6., -0.15, 0.8),
            "Работа над целью" => (2., 0., 0.35, -0.2),
            "Чтение" => (0., 0., 0.2, 0.3),
            "Близкие" => (-1., 5., -0.1, 0.5),
            "Прогулка" => (-2., 1., 0., 0.4),
            "Лента" => (0.5, 0., -0.1, -0.4),
            "Дом" => (-1., 0., 0., 0.),
            _ => (-0.5, 0., -0.1, 0.2),
        };
        strain += load + busy as f32 / 290. - 1.1;
        social += 1. + 2.8 * r.traits.extraversion - contact - if work { 0.8 } else { 0. };
        drive += amb;
        mood += joy;
        let day_label = match (work, study) {
            (true, true) => "Работа и учёба",
            (true, false) => "Работа",
            (false, true) => "Учёба",
            _ => "Свободный день",
        };
        days.push((
            day,
            format!(
                "{day_label}{} · {habit}",
                if chores { " и семья" } else { "" }
            ),
        ));
    }
    let len = days.len() as f32;
    let warmth = if r.real || r.age(t) < 18 {
        0.
    } else if r.life.last_intimacy.is_some_and(|d| d > t.plus_days(-30)) {
        -3. * len
    } else {
        need(w, r) * len * 0.52
    };
    strain -= p.fatigue * 0.021 * len;
    drive -= p.ambition * 0.004 * len;
    social -= p.company * 0.025 * len;
    let pressure = (p.company - 60.).max(0.) * 0.009
        + (p.fatigue - 60.).max(0.) * 0.015
        + (p.warmth - 70.).max(0.) * need(w, r) * 0.005;
    let mut fx = vec![
        (
            r.id,
            delta(Change::Week {
                days,
                strain,
                social,
                drive,
                warmth,
            }),
        ),
        (r.id, stat(Stat::Mood, mood * 0.4 - pressure * len)),
    ];
    if w.businesses.values().any(|b| b.owner == r.id && b.open) && len >= 5. {
        let topic = [
            "sales",
            "strategy",
            "management",
            "operations",
            "service",
            "pricing",
            "finance",
        ][(rng_for(w, r, t.0 as u64 ^ 0xCB).next_u64() % 7) as usize];
        if topic != field(r) {
            fx.push((r.id, experience(w, r, t, topic, "work", 55)));
        }
    }
    if working > 0 {
        fx.push((r.id, experience(w, r, t, field(r), "work", (working * 9 / 480).max(1))))
    }
    fx
}

/// Pick one optional activity in the time remaining after the main decision.
/// A conflict here means there was no free slot. Explicit choices still get a refusal.
pub fn free_time(w: &World, r: &Resident, t: SimTime, end: SimTime) -> Option<ResolvedAction> {
    if !available(r, t)
        || w.paths
            .get(&r.id)
            .and_then(|p| p.last_session)
            .is_some_and(|last| t.0 - last.0 < MIN_PER_DAY)
    {
        return None;
    }
    let c = habit(w, r, t);
    let mut a = ResolvedAction::new(c.primitive());
    resolve(w, r, t, r.cash_minor, &c, &mut a);
    (a.ok && t.plus_minutes(a.minutes) <= end).then_some(a)
}

// The rule-based planner still decides whether and what to study. This bounded
// second choice can only change the format, without adding cost or time.
fn study_format(
    w: &World,
    r: &Resident,
    t: SimTime,
    key: &str,
    original: &'static str,
) -> &'static str {
    let mut rng = rng_for(w, r, t.0 as u64 ^ 0x57D1);
    if !rng.chance(0.45) {
        return original;
    }
    let forecast = crate::lab::forecast(w, r, t, key);
    let formats = crate::lab::FORMATS;
    let from = formats.iter().position(|f| *f == original).unwrap();
    let cost_time = |k: &str| {
        let &(_, _, minutes, fee) = ACTIVITIES.iter().find(|a| a.0 == k).unwrap();
        (priced(w, r, t, k, fee), minutes)
    };
    let (budget, time) = cost_time(original);
    let weights: Vec<f64> = formats
        .iter()
        .enumerate()
        .map(|(i, k)| {
            let (cost, duration) = cost_time(k);
            let gain = forecast[i].gain - forecast[from].gain;
            let chance = forecast[i].probability - forecast[from].probability;
            if cost <= budget && duration <= time && gain > 0.08 && chance > 0.10 {
                gain as f64
            } else {
                0.
            }
        })
        .collect();
    if weights.iter().any(|x| *x > 0.) {
        formats[rng.weighted(&weights)]
    } else {
        original
    }
}

pub fn habit(w: &World, r: &Resident, t: SimTime) -> Choice {
    habit_at_level(w,r,t,w.price_level)
}
/// Cultural evidence is replayed without the scheduler's mutable quote. Only
/// substitute when this reproducible comparator matches the actual free-time choice.
pub(crate) fn culture_habit(w:&World,r:&Resident,t:SimTime)->Choice{
    habit_at_level(w,r,t,1.)
}
fn habit_at_level(w:&World,r:&Resident,t:SimTime,level:f64)->Choice {
    let empty = Path::default();
    let p = w.paths.get(&r.id).unwrap_or(&empty);
    let mut rng = rng_for(w, r, t.0 as u64 ^ 0xAB);
    let s = style(w, r);
    let preferred = [
        ["party", "invite", "walk"],
        ["practice", "course", "mentor"],
        ["book", "video", "conference"],
        ["series", "games", "chores"],
        ["invite", "walk", "chores"],
        ["games", "party", "phone"],
    ][s];
    let mut list = vec![];
    let mut total = 0.;
    let exhausted = (p.fatigue + (55. - r.body.energy).max(0.)) / 100.;
    let contact = r
        .relations
        .keys()
        .filter_map(|id| w.residents.get(id))
        .filter(|b| together(r, b, t) && !w.paths.get(&b.id).is_some_and(|q| q.booking.is_some()))
        .max_by_key(|b| (r.relations[&b.id] * 100.) as i32 + (rng.next_u64() % 80) as i32)
        .or_else(|| {
            w.residents.values().find(|b| {
                together(r, b, t) && !w.paths.get(&b.id).is_some_and(|q| q.booking.is_some())
            })
        });
    for &(k, _, _, fee) in &ACTIVITIES[..15] {
        if fee > 0 && r.cash_minor < priced_at(w, r, t, k, fee, level) * 3
            || k == "invite" && (contact.is_none() || p.booking.is_some())
        {
            continue;
        }
        let mut weight = 0.45
            + if preferred.contains(&k) { 2.8 } else { 0. }
            + p.habits.get(k).copied().unwrap_or_default() * 1.45;
        if learning(k) {
            weight *= (1. + p.ambition / 45. - exhausted).max(0.1);
            if k == "book" && p.library > 0 {
                weight += 1.
            }
        }
        if k == "sleep" {
            weight += exhausted * 8.
        }
        if matches!(k, "practice" | "mentor")
            && p.skills
                .values()
                .any(|v| v.error > 1. || v.theory > v.practice + 8.)
        {
            weight += 1.3;
        }
        if matches!(k, "book" | "course")
            && p.skills.values().any(|v| v.part > 0 && v.last_format == k)
        {
            weight += 1.;
        }
        if k == "invite" {
            weight += (p.company + p.warmth * 0.3) / 26.
        }
        if k == "phone" {
            weight += (1. - r.traits.conscientiousness) * 1.8
        }
        total += weight;
        list.push((k, total));
    }
    let roll = rng.f64() as f32 * total;
    let k = list
        .iter()
        .find(|x| x.1 >= roll)
        .unwrap_or(list.last().unwrap())
        .0;
    let mut key = if rng.chance(0.17) {
        SUBJECTS[(rng.next_u64() as usize) % SUBJECTS.len()].0
    } else if rng.chance(0.45) {
        field(r)
    } else {
        [
            "speaking",
            "sales",
            "marketing",
            "coding",
            "listening",
            "negotiation",
        ][s]
    };
    if let Some((name, _)) = p
        .skills
        .iter()
        .find(|(_, v)| {
            (v.part > 0 && v.last_format == k)
                || v.paused.get(k).is_some_and(|(_, part, _)| *part > 0)
        })
        .filter(|_| rng.chance(0.8))
    {
        key = name;
    }
    if matches!(k, "practice" | "mentor") && rng.chance(0.72) {
        if let Some((name, _)) = p.skills.iter().max_by(|a, b| {
            (a.1.theory - a.1.practice + a.1.error * 2.)
                .total_cmp(&(b.1.theory - b.1.practice + b.1.error * 2.))
        }) {
            key = name;
        }
    }
    let k = if p.study_model && learning(k) {
        study_format(w, r, t, key, k)
    } else {
        k
    };
    Choice {
        activity: k.into(),
        subject: if learning(k) {
            key.into()
        } else {
            String::new()
        },
        who: if k == "invite" {
            contact.map_or(0, |b| b.id)
        } else {
            0
        },
        text: String::new(),
    }
}

pub fn creative_field(work: &str) -> &'static str {
    match work {
        "song" | "album" => "music",
        "app" | "game" => "coding",
        "painting" => "drawing",
        "film" => "video",
        _ => "writing",
    }
}

pub fn enrich(w: &World, r: &Resident, t: SimTime, a: &mut ResolvedAction) {
    if let Primitive::Buy { .. } = a.primitive {
        if let Some(price) = &a.price {
            if matches!(
                price.category.as_str(),
                "books_purchase"
                    | "online_course_subscription_month"
                    | "it_course"
                    | "language_course_month"
            ) {
                a.minutes = 15;
            }
        }
    }
    let mut sub = None;
    match &a.primitive {
        Primitive::Buy { category, .. } => {
            if matches!(
                category.as_str(),
                "books_purchase"
                    | "online_course_subscription_month"
                    | "it_course"
                    | "language_course_month"
            ) {
                a.effects.push((
                    r.id,
                    delta(Change::Access {
                        course: category != "books_purchase",
                    }),
                ));
                a.note.push_str(" · материал доступен для занятий");
            }
        }
        Primitive::Contribute { .. } => sub = Some("projects"),
        Primitive::StudyLanguage { .. } => sub = Some("language"),
        Primitive::SpendTime {
            activity: Activity::WorkExtra,
            ..
        } => sub = Some(field(r)),
        Primitive::SpendTime {
            activity: Activity::Exercise,
            ..
        } => sub = Some("fitness"),
        Primitive::SpendTime {
            activity: Activity::Socialize,
            ..
        } => sub = Some("networking"),
        Primitive::Advertise { .. } => sub = Some("marketing"),
        Primitive::Hire { .. } => sub = Some("hiring"),
        Primitive::AddProduct { .. } => sub = Some("product"),
        Primitive::SetPrice { .. } => sub = Some("pricing"),
        Primitive::StartBusiness { .. } => sub = Some("strategy"),
        Primitive::AskRaise => sub = Some("negotiation"),
        Primitive::Post { .. } => sub = Some("writing"),
        Primitive::CreateWork { work, .. } => sub = Some(creative_field(work)),
        Primitive::Meet { who, .. } if a.effects.iter().any(|(id, _)| id == who) => {
            sub = Some("listening")
        }
        Primitive::HostEvent { .. } => sub = Some("hospitality"),
        Primitive::Deposit { .. } | Primitive::Repay { .. } => sub = Some("finance"),
        _ => {}
    }
    if let Some(key) = sub {
        a.effects.push((
            r.id,
            experience(w, r, t, key, "experience", a.minutes.clamp(5, 90)),
        ))
    }
    if !matches!(a.primitive, Primitive::Leisure { .. }) {
        let changes: Vec<_> = a
            .effects
            .iter()
            .filter_map(|(id, d)| {
                if let Delta::Relation { with, d } = d {
                    Some((*id, tie(*with, d * 0.45, d * 0.8, d * 0.3, -d * 0.5)))
                } else {
                    None
                }
            })
            .collect();
        a.effects.extend(changes);
    }
}
pub fn context(w: &World, r: &Resident, t: SimTime) -> String {
    let empty = Path::default();
    let p = w.paths.get(&r.id).unwrap_or(&empty);
    let mut recent = Vec::new();
    for e in p.history.iter().rev().filter(|e| !e.subject.is_empty()) {
        if recent.contains(&e.subject) {
            continue;
        }
        recent.push(e.subject.clone());
        if recent.len() == 3 {
            break;
        }
    }
    let levels = recent
        .iter()
        .map(|k| {
            let x = skill(w, r.id, k, t);
            format!(
                "{k} theory {:.1} practice {:.1} misconceptions {:.1}",
                x.theory, x.practice, x.error
            )
        })
        .collect::<Vec<_>>()
        .join(", ");
    let field = field(r);
    let interest = SUBJECTS[rng_for(w, r, 0x22).next_u64() as usize % SUBJECTS.len()].0;
    let last = p
        .history
        .iter()
        .rev()
        .find(|e| e.activity != "work")
        .map_or("", |e| e.note.as_str());
    let date = p.booking.as_ref().map_or(String::new(), |b| {
        format!(
            "Meeting {} 18:00 with #{}.",
            b.when.date_string(),
            if b.host == r.id { b.guest } else { b.host }
        )
    });
    format!(
        "{} · fatigue {:.0}, missing company {:.0}, ambition shift {:+.1}. {} {} {}. Work topic {field}, other interest {interest}. A possibility: {}. Pick your own topic. When studying, include its subject ID. Try practice after theory, feedback after mistakes. Follow your tastes.\n",
        STYLES[style(w, r)],
        p.fatigue,
        p.company,
        p.ambition,
        levels,
        last,
        date,
        habit(w, r, t).label()
    )
}
pub fn dossier(w: &World, r: &Resident) -> Value {
    let empty = Path::default();
    let p = w.paths.get(&r.id).unwrap_or(&empty);
    let t = w.now;
    let next = t.next_periodic(crate::sim::weekly_phase(r.id), MIN_PER_WEEK);
    let fmt = |at: SimTime| {
        format!(
            "{} {:02}:{:02}",
            at.date_string(),
            at.minute_of_day() / 60,
            at.minute_of_day() % 60
        )
    };
    let skills=SUBJECTS.iter().map(|&(k,label,group)|{
        let x=skill(w,r.id,k,t);
        let forecasts=crate::lab::FORMATS.into_iter().zip(crate::lab::forecast(w,r,t,k)).collect::<BTreeMap<_,_>>();
        json!({"id":k,"name":label,"group":group,"forecast":forecasts,"level":x.level(),"state":x,"loss":p.skills.get(k).map_or(0.,|v|v.level()-x.level())})
    }).collect::<Vec<_>>();
    let activities=ACTIVITIES.iter().map(|&(k,label,minutes,fee)|json!({"id":k,"label":label,"minutes":minutes,"cost":priced(w,r,t,k,fee)/100,"learn":learning(k)})).collect::<Vec<_>>();
    let contacts=w.residents.values().filter(|b|b.alive&&b.id!=r.id).map(|b|json!({"id":b.id,"name":b.name,"local":together(r,b,t),"bond":p.ties.get(&b.id),"date":!r.real&&!b.real&&r.age(t)>=18&&b.age(t)>=18})).collect::<Vec<_>>();
    let history = p
        .history
        .iter()
        .rev()
        .map(|e| json!({"date":e.at.date_string(),"event":e}))
        .collect::<Vec<_>>();
    let booking=p.booking.as_ref().map(|b|json!({"date":fmt(b.when),"place":b.place,"name":w.residents[&if b.host==r.id{b.guest}else{b.host}].name}));
    json!({"style":STYLES[style(w,r)],"fatigue":p.fatigue,"company":p.company,"warmth":(!r.real&&r.age(t)>=18&&need(w,r)>0.).then_some(p.warmth),"drive":p.ambition,
        "study_model":p.study_model,"study_version":crate::lab::VERSION,"activities":activities,"skills":skills,"contacts":contacts,"history":history,"years":p.years,"booking":booking,"next":fmt(next),
        "days":p.days.iter().map(|(day,label)|(day.date_string(),label)).collect::<Vec<_>>(),
        "enabled":available(r,t),"pending":p.pending,"last":p.last_player,"library":p.library,"course":p.course_until.filter(|u|*u>t).map(|u|u.date_string()),"suggestion":habit(w,r,next)})
}
