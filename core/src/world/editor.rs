//! R6: an allow-list shared by snapshot, preview and the write barrier.
//! A patch stores intent, not a copy of Resident. Historical GodOps are untouched.
use super::*;
use crate::{life, pack::Pack};
use anyhow::{Result, bail, ensure};
use serde_json::{Value, json};

pub type Changes = BTreeMap<String, Value>;
type Choices = Vec<(String, String)>;
#[derive(Clone, Serialize)]
pub struct Field {
    pub key: String,
    pub section: &'static str,
    pub label: String,
    pub kind: &'static str,
    pub value: Value,
    pub mixed: bool,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub choices: Choices,
    pub min: f64,
    pub max: f64,
    pub hint: &'static str,
    pub cause: &'static str,
}

const MAX_MONEY: f64 = 1_000_000_000_000.;
fn options(xs: &[(&str, &str)]) -> Choices {
    xs.iter()
        .map(|(k, l)| (k.to_string(), l.to_string()))
        .collect()
}
fn uah(n: i64) -> f64 {
    n as f64 / 100.
}
fn minor(n: &Value) -> i64 {
    (n.as_f64().unwrap_or_default() * 100.).round() as i64
}
fn scalar(n: &Value) -> f32 {
    n.as_f64().unwrap_or_default() as f32
}
fn num(n: &Value) -> u32 {
    n.as_u64().unwrap_or_default() as u32
}
fn boolean(n: &Value) -> bool {
    n.as_bool().unwrap_or_default()
}
fn string(n: &Value) -> String {
    n.as_str().unwrap_or_default().trim().to_owned()
}
fn number_eq(a: &Value, b: &Value) -> bool {
    a == b || a.as_f64().is_some() && a.as_f64() == b.as_f64()
}
impl Field {
    fn verify(&self, v: &Value) -> Result<()> {
        let ok = match self.kind {
            "money" | "number" | "integer" => v.as_f64().is_some_and(|x| {
                x.is_finite()
                    && (self.min..=self.max).contains(&x)
                    && (self.kind != "integer" || v.is_u64())
                    && (self.kind != "money" || (x * 100. - (x * 100.).round()).abs() < 0.0001)
            }),
            "bool" => v.is_boolean(),
            "select" => self.choices.iter().any(|(k, _)| v.as_str() == Some(k)),
            "lines" => v.as_array().is_some_and(|xs| {
                xs.len() <= 300
                    && xs.iter().all(|x| {
                        x.as_str()
                            .is_some_and(|s| !s.trim().is_empty() && s.len() <= 6000)
                    })
            }),
            "required" | "text" | "action" => v.as_str().is_some_and(|s| {
                s.chars().count() <= self.max as usize
                    && (self.kind == "text" || !s.trim().is_empty())
            }),
            _ => false,
        };
        ensure!(
            ok,
            "Проверьте поле «{}» и его допустимые значения",
            self.label
        );
        Ok(())
    }
}

impl World {
    pub fn check_targets(&self, ids: &[u32]) -> Result<()> {
        ensure!(
            !ids.is_empty()
                && ids.len() <= 5000
                && ids.iter().collect::<BTreeSet<_>>().len() == ids.len()
                && ids.iter().all(|id| self.residents.contains_key(id)),
            "Проверьте состав выбора: нет жителя или повторяется номер"
        );
        Ok(())
    }
    fn fields(&self, pack: &Pack, id: u32, group: bool) -> Vec<Field> {
        let r = &self.residents[&id];
        let mut fields = Vec::new();
        let mut section = "Профиль";
        macro_rules! field {
            ($key:expr,$label:expr,$kind:expr,$value:expr,$min:expr,$max:expr,$choices:expr,$hint:expr,$cause:expr) => {{
                fields.push(Field {
                    key: ($key).to_string(),
                    label: ($label).to_string(),
                    section,
                    kind: $kind,
                    value: json!($value),
                    mixed: false,
                    min: $min as f64,
                    max: $max as f64,
                    choices: $choices,
                    hint: $hint,
                    cause: $cause,
                });
            }};
        }
        macro_rules! data {
            ($key:expr,$label:expr,$kind:expr,$value:expr,$min:expr,$max:expr,$hint:expr) => {
                field!($key, $label, $kind, $value, $min, $max, vec![], $hint, "")
            };
            ($key:expr,$label:expr,$kind:expr,$value:expr,$min:expr,$max:expr) => {
                data!($key, $label, $kind, $value, $min, $max, "")
            };
        }
        macro_rules! select {
            ($key:expr,$label:expr,$value:expr,$options:expr,$hint:expr) => {
                field!($key, $label, "select", $value, 0, 0, $options, $hint, "")
            };
        }
        macro_rules! read {
            ($key:expr,$label:expr,$value:expr,$hint:expr,$cause:expr) => {
                field!($key, $label, "read", $value, 0, 0, vec![], $hint, $cause)
            };
        }

        let tiers = options(&[
            ("budget", "Эконом"),
            ("standard", "Стандарт"),
            ("premium", "Премиум"),
        ]);
        data!(
            "name",
            "Имя",
            "required",
            r.name,
            0,
            120,
            "Новые обращения и досье. Цитаты из прошлого не меняются."
        );
        data!(
            "age",
            "Возраст, лет",
            "integer",
            r.age(self.now),
            0,
            120,
            "Меняет дату рождения и доступность решений."
        );
        select!(
            "sex",
            "Пол",
            r.sex,
            options(&[("Female", "Женский"), ("Male", "Мужской")]),
            "Сохраняются семейные ограничения."
        );
        select!(
            "lifestyle",
            "Уровень жизни",
            r.lifestyle,
            tiers.clone(),
            "Влияет на потребление."
        );
        data!(
            "observed",
            "Наблюдение",
            "bool",
            r.observed.unwrap_or(false),
            0,
            0
        );
        select!(
            "attention",
            "Внимание, недель",
            r.attention.unwrap_or(1).to_string(),
            options(&[
                ("0", "Только локальные решения"),
                ("1", "1 · по умолчанию"),
                ("2", "2"),
                ("4", "4")
            ]),
            ""
        );
        if r.real {
            read!(
                "protected",
                "Защищённый профиль",
                "Реальный человек",
                "Без смерти, болезней и изменения романтики.",
                ""
            );
        }
        read!(
            "born",
            "Дата рождения",
            r.born.date_string(),
            "Пересчитывается от возраста. Возраст не меняет факты прошлого.",
            "age"
        );
        read!(
            "life_state",
            "Состояние жизни",
            r.alive,
            "Для реальных людей статус защищён.",
            ""
        );
        section = "Работа";
        data!(
            "profession",
            "Профессия",
            "text",
            r.profession.as_deref().unwrap_or_default(),
            0,
            140,
            "Смена профессии прекращает договор. Пусто — уйти с работы."
        );
        data!(
            "wage",
            "Оклад, ₴/мес.",
            "money",
            uah(r.wage_minor),
            0,
            100_000_000,
            "Базовый оклад до налогов и индексации. Договор, сфера и график сохраняются."
        );
        select!(
            "field",
            "Сфера",
            r.profession
                .as_deref()
                .filter(|p| *p != "unemployed")
                .map(|_| life::field(r)),
            life::SUBJECTS
                .iter()
                .map(|(k, l, _)| (k.to_string(), l.to_string()))
                .collect(),
            "Свободное название профессии сохраняется."
        );
        select!(
            "schedule",
            "График",
            r.profession
                .as_deref()
                .filter(|p| *p != "unemployed")
                .map(|_| r
                    .occupation
                    .as_ref()
                    .map(|o| o.schedule)
                    .unwrap_or(WorkSchedule::FullTime)),
            options(&[
                ("full_time", "Полный день"),
                ("part_time", "Неполный день"),
                ("shifts", "Смены 2/2"),
                ("freelance", "Заказы без оклада")
            ]),
            "Заказы несовместимы с окладом и договором."
        );
        read!(
            "employer",
            "Работодатель",
            r.employer
                .and_then(|b| self.businesses.get(&b).map(|v| &v.name)),
            "Нанимает сама компания. Смена профессии или города завершает договор.",
            "profession"
        );
        data!(
            "degree_level",
            "Образование · ступень",
            "integer",
            r.degree_level,
            0,
            4,
            "0 — нет, 1 — колледж, 2 — бакалавр, 3 — магистр, 4 — доктор."
        );
        data!(
            "degree_program",
            "Специальность диплома",
            "text",
            r.degree_program,
            0,
            160
        );
        if let Some(s) = r.studying.as_ref().filter(|_| !group) {
            data!(
                "study_months",
                format!("Учёба · {} · осталось месяцев", s.program),
                "integer",
                s.months_left,
                1,
                180
            );
            data!(
                "study_cost",
                "Плата за учёбу, ₴/мес.",
                "money",
                uah(s.tuition_month_minor),
                0,
                1_000_000
            );
            data!(
                "study_bonus",
                "Прибавка навыка за выпуск",
                "number",
                s.skill_bonus,
                0,
                100
            );
        }
        read!(
            "job_since",
            "Начало работы",
            r.job_since.map(|t| t.date_string()),
            "Обновится при смене занятия, но не при изменении оклада.",
            "profession"
        );
        read!(
            "last_raise",
            "Последнее повышение",
            r.last_raise.map(|t| t.date_string()),
            "Факт симуляции. Правка оклада не считается повышением через переговоры.",
            "wage"
        );
        section = "Тело и здоровье";
        for (k, l, v) in [
            ("health", "Здоровье", r.body.health),
            ("energy", "Энергия", r.body.energy),
            ("fitness", "Форма", r.body.fitness),
            ("appearance", "Внешность", r.body.appearance),
            ("mood", "Настроение", r.body.mood),
        ] {
            data!(k, l, "number", v, 0, 100);
        }
        if !group {
            // A missing observation still has a real input weight (zero).
            // Keep already observed non-routine entries from older saves too.
            let path = self.paths.get(&id);
            let mut habits = life::routines()
                .iter()
                .map(|&(key, label, _, _)| (key, label))
                .collect::<BTreeMap<_, _>>();
            if let Some(p) = path {
                for key in p.habits.keys() {
                    habits.entry(key).or_insert(key);
                }
            }
            for (key, label) in habits {
                let value = path
                    .and_then(|p| p.habits.get(key))
                    .copied()
                    .unwrap_or_default();
                data!(
                    format!("habit.{key}"),
                    format!("Привычка · {label}"),
                    "number",
                    value,
                    0,
                    1,
                    "Сила склонности, не обещание действия. Без наблюдений — 0. Прошлые занятия не меняются."
                );
            }
        }
        if !r.real && !group {
            for (i, c) in r.conditions.iter().enumerate() {
                let label = crate::health::kind(&c.kind).map_or(c.kind.as_str(), |k| k.ru);
                data!(
                    format!("condition.{i}"),
                    format!("{label} · тяжесть"),
                    "integer",
                    c.severity,
                    0,
                    3,
                    "0 — снять текущее состояние. Журнал не стирается."
                );
            }
            select!(
                "illness",
                "Добавить состояние",
                Value::Null,
                crate::health::KINDS
                    .iter()
                    .map(|k| (k.id.to_string(), k.ru.to_string()))
                    .collect(),
                "Новое состояние, лёгкая степень."
            );
        }
        read!(
            "service",
            "На службе",
            r.deployed,
            "Влияет на возможность работать. Решение симуляции.",
            ""
        );
        read!(
            "jail",
            "Заключение до",
            r.jail_until.map(|t| t.date_string()),
            "Правовые последствия в журнале защищены.",
            ""
        );
        section = "Характер";
        for (k, l, v) in [
            ("openness", "Открытость", r.traits.openness),
            (
                "conscientiousness",
                "Добросовестность",
                r.traits.conscientiousness,
            ),
            ("extraversion", "Экстраверсия", r.traits.extraversion),
            (
                "agreeableness",
                "Доброжелательность",
                r.traits.agreeableness,
            ),
            ("neuroticism", "Нейротизм", r.traits.neuroticism),
        ] {
            data!(k, l, "number", v, 0, 1);
        }
        let path = self.paths.get(&id);
        for (k, l, v) in [
            ("fatigue", "Усталость", path.map(|p| p.fatigue)),
            ("warmth", "Тепло", path.map(|p| p.warmth)),
            ("company", "Общение", path.map(|p| p.company)),
            ("ambition", "Амбиции", path.map(|p| p.ambition)),
        ] {
            if k == "ambition" {
                data!(k, l, "number", v.unwrap_or_default(), -30, 30);
            } else {
                data!(k, l, "number", v.unwrap_or_default(), 0, 100);
            }
        }
        section = "Навыки";
        data!(
            "skill",
            "Общий навык",
            "number",
            r.skill,
            0,
            100,
            "Входит в рабочий уровень. Не добавляет практику и не гарантирует прироста на занятии."
        );
        read!(
            "effective",
            "Рабочий навык с практикой",
            life::effective(self, r, life::field(r), self.now),
            "Пересчитывается из общего навыка, практики, теории и ошибок по сфере.",
            "skill"
        );
        if !group {
            let topic = life::field(r);
            let current = life::skill(self, id, topic, self.now);
            let title = life::SUBJECTS
                .iter()
                .find(|s| s.0 == topic)
                .map_or(topic, |s| s.1);
            read!(
                "practice_ceiling",
                format!("Предел тренировки · {title}"),
                current.practice_ceiling(),
                "В начале предел практики 40. Реальные рабочие случаи повышают предел, общий навык его не меняет.",
                "skill"
            );
            read!(
                "practice_cases",
                format!("Рабочие случаи · {title}"),
                current.cases,
                "Счётчик опыта в этой сфере. Прошлые занятия не редактируются.",
                "practice_ceiling"
            );
        }
        for (k, l, category) in life::SUBJECTS {
            let s = life::skill(self, id, k, self.now);
            data!(
                format!("practice.{k}"),
                format!("{l} · практика · {category}"),
                "number",
                s.practice,
                0,
                100
            );
            data!(
                format!("theory.{k}"),
                format!("{l} · теория · {category}"),
                "number",
                s.theory,
                0,
                100
            );
            data!(
                format!("error.{k}"),
                format!("{l} · ошибки"),
                "number",
                s.error,
                0,
                100
            );
        }
        let portrait = json!(r.portrait.clone().unwrap_or_default());
        for (part, items) in [
            (
                "Биография",
                "headline:Заголовок|essence:Внутренний голос|biography:Биография|history.childhood:Детство|history.family:Семья в детстве|history.education_path:История учёбы|history.career:Карьера|history.turning_points:Поворотные моменты|secrets:Секреты",
            ),
            (
                "Внешность",
                "appearance.height_cm:Рост, см|appearance.build:Телосложение|appearance.hair:Волосы|appearance.eyes:Глаза|appearance.skin:Кожа|appearance.face:Лицо|appearance.style:Стиль|appearance.voice:Голос|appearance.distinguishing:Приметы|appearance.attractiveness:Привлекательность в описании",
            ),
            (
                "Психология",
                "mind.intelligence:Интеллект|mind.talents:Таланты|mind.education:Образование в описании|mind.learning_style:Стиль учёбы|mind.way_of_thinking:Мышление|personality.summary:Характер|personality.temperament:Темперамент|personality.values:Ценности|personality.fears:Страхи|personality.dreams:Мечты|personality.flaws:Недостатки|personality.quirks:Причуды|personality.humor:Юмор|personality.speech_style:Манера речи",
            ),
            (
                "Быт",
                "daily_life.home:Дом|daily_life.habits:Привычки|daily_life.hobbies:Увлечения|daily_life.tastes:Вкусы|daily_life.wardrobe:Гардероб|relationships.love_life:Личная жизнь|relationships.friends:Друзья|relationships.family_members:Семья в описании",
            ),
            (
                "Цели и память",
                "goals.short_term:Ближайшие цели|goals.long_term:Жизненные цели|memories:Воспоминания",
            ),
        ] {
            section = part;
            for spec in items.split('|') {
                let Some((path, label)) = spec.split_once(':') else {
                    continue;
                };
                if r.real && path == "relationships.love_life" {
                    continue;
                }
                let key = format!("portrait.{path}");
                let val = portrait
                    .pointer(&format!("/{}", path.replace('.', "/")))
                    .cloned()
                    .unwrap_or_else(|| json!([]));
                if val.is_number() {
                    data!(
                        key,
                        label,
                        "number",
                        r.portrait.as_ref().map(|_| val),
                        0,
                        if path.ends_with("height_cm") {
                            300
                        } else {
                            100
                        },
                        "Описание не переигрывает создание персонажа."
                    );
                } else if val.is_array() {
                    data!(
                        key,
                        label,
                        "lines",
                        val,
                        0,
                        0,
                        "По одной записи на строке. Изменяется весь список."
                    );
                } else {
                    data!(
                        key,
                        label,
                        "text",
                        val,
                        0,
                        6000,
                        "Текст портрета, не подмена фактов журнала."
                    );
                }
            }
        }
        data!(
            "memory",
            "Добавить воспоминание",
            "action",
            Value::Null,
            0,
            1500
        );
        data!(
            "whisper",
            "Внутренний голос · передать мысль",
            "action",
            Value::Null,
            0,
            1500,
            "Появится сообщение и пробуждение."
        );
        section = "Деньги";
        data!(
            "cash",
            "Наличные, ₴",
            "money",
            uah(r.cash_minor),
            -MAX_MONEY,
            MAX_MONEY,
            "Установить сумму, не прибавлять."
        );
        data!(
            "add",
            "Добавить или снять, ₴",
            "money",
            Value::Null,
            -MAX_MONEY,
            MAX_MONEY,
            "Операция со знаком, а не текущий баланс."
        );
        data!(
            "shock",
            "Списать, %",
            "integer",
            Value::Null,
            1,
            100,
            "От положительного остатка."
        );
        data!(
            "deposit",
            "Депозит, ₴",
            "money",
            uah(r.deposit_minor),
            0,
            MAX_MONEY,
            "Правка капитала, не перевод."
        );
        data!("credit", "Кредитный рейтинг", "number", r.credit, 0, 100);
        data!(
            "stipend",
            "Выплата, ₴/мес.",
            "integer",
            r.stipend.unwrap_or_default(),
            0,
            1_000_000
        );
        read!(
            "worth",
            "Капитал, ₴",
            crate::stats::net_worth(self, pack, r).total_uah,
            "Досье: наличные, депозит, доли и жильё по модели района минус долги. Прочее имущество не входит.",
            "cash"
        );
        read!(
            "liquid",
            "Наличные и вклад в досье, ₴",
            uah(r.cash_minor) + uah(r.deposit_minor),
            "В прежнем досье сбережения показывались вместе.",
            "deposit"
        );
        read!(
            "estates",
            "Дополнительная недвижимость и транспорт, ₴",
            r.properties.iter().map(|a| uah(a.value_minor)).sum::<f64>()
                + r.vehicles.iter().map(|a| uah(a.value_minor)).sum::<f64>(),
            "Отдельно от капитала досье. Выберите один профиль для переоценки.",
            "home_value"
        );
        if !group {
            for loan in &r.loans {
                let n = loan.id;
                data!(
                    format!("loan.{n}"),
                    format!("Долг №{n} · {} · ₴", loan.kind),
                    "money",
                    uah(loan.principal_minor),
                    0,
                    MAX_MONEY,
                    "0 — снять долг и освободить залог без списания денег."
                );
                data!(
                    format!("apr.{n}"),
                    format!("Долг №{n} · годовая ставка, доля"),
                    "number",
                    loan.apr,
                    0,
                    2
                );
                data!(
                    format!("months.{n}"),
                    format!("Долг №{n} · месяцев"),
                    "integer",
                    loan.months_left,
                    1,
                    600
                );
                read!(
                    format!("payment.{n}"),
                    format!("Долг №{n} · платёж, ₴"),
                    uah(loan.payment_minor),
                    "Пересчёт аннуитета по долгу, ставке и сроку.",
                    "credit"
                );
            }
        }
        read!(
            "bankruptcy",
            "Банкротство до",
            r.bankrupt_until.map(|t| t.date_string()),
            "Последствие прошлых обязательств.",
            "credit"
        );
        section = "Имущество";
        data!(
            "home",
            "Своё жильё",
            "bool",
            r.owns_home,
            0,
            0,
            "При снятии владения оценка обнуляется. Ипотеку нужно закрыть."
        );
        data!(
            "home_value",
            "Оценка жилья, ₴",
            "money",
            uah(r.home_value_minor),
            0,
            MAX_MONEY,
            "Нужна при выдаче жилья."
        );
        if !group {
            for a in &r.properties {
                data!(
                    format!("property.{}", a.id),
                    format!("{} · {} · оценка, ₴", a.city, a.kind),
                    "money",
                    uah(a.value_minor),
                    1,
                    MAX_MONEY
                );
                data!(
                    format!("rent.{}", a.id),
                    format!("{} · {} · аренда, ₴", a.city, a.kind),
                    "money",
                    uah(a.rent_minor),
                    0,
                    MAX_MONEY
                );
            }
            for a in &r.vehicles {
                data!(
                    format!("vehicle.{}", a.id),
                    format!("{} · оценка, ₴", a.name),
                    "money",
                    uah(a.value_minor),
                    1,
                    MAX_MONEY
                );
                data!(
                    format!("condition_car.{}", a.id),
                    format!("{} · состояние", a.name),
                    "number",
                    a.condition,
                    0,
                    1
                );
                data!(
                    format!("insurance.{}", a.id),
                    format!("{} · страховка", a.name),
                    "bool",
                    a.insured,
                    0,
                    0
                );
            }
            for (i, item) in r.items.iter().enumerate() {
                select!(
                    format!("item.{i}"),
                    format!("{} №{}", item.category, i + 1),
                    item.tier,
                    tiers.clone(),
                    ""
                );
            }
        }
        data!(
            "gift",
            "Подарить вещь · категория",
            "action",
            Value::Null,
            0,
            100,
            "Добавление, не замена."
        );
        select!(
            "tier",
            "Качество подарка",
            Value::Null,
            tiers,
            "Выберите вместе с подарком."
        );
        section = "Адрес и документы";
        let cities = pack
            .migration
            .cities
            .iter()
            .map(|c| (c.id.clone(), c.name.clone()))
            .collect::<Choices>();
        let countries = pack
            .migration
            .countries
            .iter()
            .map(|c| (c.id.clone(), c.name.clone()))
            .collect::<Choices>();
        select!(
            "city",
            "Город",
            r.city,
            cities.clone(),
            "Переезд прекращает договор, меняет жильё и настроение. Проверьте район."
        );
        let mut districts = pack
            .world
            .district
            .iter()
            .map(|d| (d.id.clone(), d.name.clone()))
            .collect::<BTreeMap<_, _>>();
        for city in &pack.migration.cities {
            for d in &city.districts {
                districts.entry(d.clone()).or_insert_with(|| d.clone());
            }
        }
        select!(
            "district",
            "Район",
            r.district,
            districts.into_iter().collect(),
            "В своём городе — без увольнения."
        );
        select!(
            "move_plan",
            "План переезда",
            r.move_plan.as_deref().unwrap_or_default(),
            std::iter::once(("".into(), "Нет".into()))
                .chain(cities)
                .collect(),
            ""
        );
        select!(
            "citizenship",
            "Гражданство",
            r.citizenship,
            countries.clone(),
            "Смена аннулирует прежний ВНЖ и срок визита."
        );
        select!(
            "permit",
            "ВНЖ · страна",
            r.permit.as_ref().map_or("", |p| &p.country),
            std::iter::once(("".into(), "Отозвать / нет".into()))
                .chain(countries)
                .collect(),
            "При выдаче укажите срок и право работы."
        );
        data!(
            "permit_days",
            "ВНЖ · осталось дней",
            "integer",
            r.permit
                .as_ref()
                .map(|p| (p.until.0 - self.now.0).div_euclid(1440)),
            1,
            36525
        );
        data!(
            "permit_work",
            "ВНЖ · разрешение на работу",
            "bool",
            r.permit.as_ref().map(|p| p.allows_work),
            0,
            0
        );
        if !group {
            for (i, v) in r.visas.iter().enumerate() {
                data!(
                    format!("visa.{i}"),
                    format!("Виза {} · осталось дней", v.country),
                    "integer",
                    (v.until.0 - self.now.0).div_euclid(1440),
                    0,
                    36525,
                    "0 — отозвать."
                );
                data!(
                    format!("stay.{i}"),
                    format!("Виза {} · срок пребывания", v.country),
                    "integer",
                    v.stay_days,
                    1,
                    36525
                );
            }
        }
        for k in pack
            .migration
            .countries
            .iter()
            .flat_map(|c| c.languages.iter())
            .chain(r.languages.keys())
            .collect::<BTreeSet<_>>()
        {
            data!(
                format!("lang.{k}"),
                format!("Язык · {k}"),
                "number",
                r.languages.get(k),
                0,
                1
            );
        }
        read!(
            "home_city",
            "Родной город",
            r.home_city,
            "Место начала жизни, не текущий адрес.",
            "city"
        );
        read!(
            "away",
            "Временная поездка",
            r.away
                .as_ref()
                .map(|(city, t)| format!("{} · до {}", city, t.date_string())),
            "Заканчивается по календарю или при переезде.",
            "city"
        );
        read!(
            "visitor",
            "Гостевой срок до",
            r.visitor_until.map(|t| t.date_string()),
            "Учитывается при смене гражданства и ВНЖ.",
            "permit"
        );
        read!(
            "cases",
            "Открытые заявления",
            r.cases.iter().filter(|x| x.open).count(),
            "Прошлую подачу и решение ведомства нельзя переписать.",
            ""
        );
        read!(
            "offer",
            "Предложение из страны",
            r.offer.as_ref().map(|x| &x.country),
            "Чужое решение, не договор.",
            ""
        );
        section = "Семья и связи";
        data!(
            "followers",
            "Подписчики",
            "integer",
            r.followers,
            0,
            u32::MAX
        );
        select!(
            "family_plan",
            "Планы на детей",
            r.family_plan,
            options(&[
                ("neutral", "Без планов"),
                ("want", "Хочет"),
                ("avoid", "Не хочет")
            ]),
            ""
        );
        if !group {
            if !r.real {
                read!(
                    "marital",
                    "Семейное положение",
                    r.marital.ru(),
                    "Обоюдная связь или брак.",
                    "partner"
                );
                read!(
                    "partner_since",
                    "Начало отношений",
                    r.partner_since.map(|t| t.date_string()),
                    "Пересчитывается у обоих при изменении пары.",
                    "partner"
                );
            }
            read!(
                "pregnancy",
                "Ожидается ребёнок",
                r.pregnant.map(|(due, _)| due.date_string()),
                "Идущая беременность не редактируется через семейные планы.",
                "family_plan"
            );
            let people = self
                .residents
                .values()
                .filter(|p| p.id != id)
                .map(|p| (p.id.to_string(), format!("{} · №{}", p.name, p.id)))
                .collect::<Choices>();
            read!(
                "children",
                "Дети",
                r.children
                    .iter()
                    .filter_map(|id| self.residents.get(id).map(|p| &p.name))
                    .collect::<Vec<_>>(),
                "Задаётся родителями у ребёнка.",
                "mother"
            );
            for (k, l, v) in [("mother", "Мать", r.mother), ("father", "Отец", r.father)] {
                select!(
                    k,
                    l,
                    v.unwrap_or_default().to_string(),
                    std::iter::once(("0".into(), "Нет".into()))
                        .chain(people.clone())
                        .collect(),
                    "Связь обновится у родителя и ребёнка."
                );
            }
            if !r.real {
                select!(
                    "partner",
                    "Партнёр",
                    r.partner.unwrap_or_default().to_string(),
                    std::iter::once(("0".into(), "Нет".into()))
                        .chain(people.clone())
                        .collect(),
                    "Связь и расставание меняют обоих. Только свободные вымышленные взрослые."
                );
                if r.partner.is_some() {
                    data!(
                        "married",
                        "В браке",
                        "bool",
                        r.marital == Marital::Married,
                        0,
                        0,
                        "Семейное положение меняется у обоих."
                    );
                }
            }
            for (who, name) in &people {
                let peer = who.parse::<u32>().unwrap_or_default();
                if r.relations.contains_key(&peer)
                    || r.following.contains(&peer)
                    || self.residents[&peer].relations.contains_key(&id)
                    || path.is_some_and(|p| p.ties.contains_key(&peer))
                {
                    data!(
                        format!("relation.{who}"),
                        format!("Близость ↔ {name}"),
                        "number",
                        r.relations.get(&peer),
                        -1,
                        1,
                        "Меняет отношение в обе стороны."
                    );
                    let tie = path
                        .and_then(|p| p.ties.get(&peer))
                        .cloned()
                        .unwrap_or_default();
                    for (k, l, v) in [
                        ("trust", "Доверие", tie.trust),
                        ("respect", "Уважение", tie.respect),
                        ("affection", "Привязанность", tie.affection),
                        ("hurt", "Обида", tie.hurt),
                    ] {
                        if k == "affection" && (r.real || self.residents[&peer].real) {
                            continue;
                        }
                        data!(
                            format!("{k}.{who}"),
                            format!("{l} к {name}"),
                            "number",
                            v,
                            if k == "hurt" { 0 } else { -1 },
                            1,
                            "Направленное чувство этого человека. Не навязывает ответное."
                        );
                    }
                    read!(
                        format!("back.{who}"),
                        format!("Отношение ко мне · {name}"),
                        self.residents[&peer].relations.get(&id),
                        "Меняется через близость.",
                        ""
                    );
                    data!(
                        format!("follow.{who}"),
                        format!("Подписка · {name}"),
                        "bool",
                        r.following.contains(&peer),
                        0,
                        0,
                        "Изменит личную ленту и аудиторию второго жителя на одного."
                    );
                }
            }
            select!(
                "peer",
                "Новая связь · с кем",
                Value::Null,
                people,
                "Укажите также близость."
            );
            data!(
                "closeness",
                "Новая связь · взаимная близость",
                "number",
                Value::Null,
                -1,
                1
            );
        } else if self.residents.len() >= 2 {
            data!(
                "meeting",
                "Устроить встречу · тема",
                "action",
                Value::Null,
                0,
                1000,
                "Для 2–12 живых участников."
            );
        }
        section = "Проекты";
        if !group {
            for b in self
                .businesses
                .values()
                .filter(|b| b.owner == id || b.stakes.contains_key(&id))
            {
                read!(
                    format!("business.{}", b.id),
                    format!("Доля · {}", b.name),
                    if b.owner == id {
                        b.owner_share()
                    } else {
                        b.stakes[&id]
                    },
                    "Владение компанией меняется договором, не правкой одной стороны.",
                    ""
                );
            }
            read!(
                "initiatives",
                "Инициативы",
                self.initiatives.personal(id).count(),
                "Открывайте документы в досье. Результаты и согласия общие.",
                ""
            );
            read!(
                "memberships",
                "Группы",
                self.groups
                    .values()
                    .filter(|g| g.members.contains(&id))
                    .map(|g| &g.name)
                    .collect::<Vec<_>>(),
                "Состав меняется через участие в мире.",
                ""
            );
        }
        if !group {
            if let Some(a) = self.agendas.get(&id) {
                for plan in &a.active {
                    data!(
                        format!("goal.{}", plan.id),
                        format!("Цель №{}", plan.id),
                        "required",
                        plan.goal,
                        0,
                        500
                    );
                    data!(
                        format!("next.{}", plan.id),
                        format!("Следующий шаг №{}", plan.id),
                        "required",
                        plan.next,
                        0,
                        500
                    );
                }
            }
            for work in &r.works {
                if work.published.is_none() {
                    data!(
                        format!("work.{}", work.id),
                        format!("Произведение №{}", work.id),
                        "required",
                        work.title,
                        0,
                        160
                    );
                    data!(
                        format!("quality.{}", work.id),
                        format!("Качество · {}", work.title),
                        "number",
                        work.quality,
                        0,
                        100
                    );
                    data!(
                        format!("remaining.{}", work.id),
                        format!("Месяцев до выпуска · {}", work.title),
                        "integer",
                        work.months_left,
                        1,
                        240
                    );
                } else {
                    read!(
                        format!("published.{}", work.id),
                        "Опубликовано",
                        work.title,
                        "Историческая запись.",
                        ""
                    );
                }
            }
            for project in self.projects.for_member(id) {
                read!(
                    format!("shared.{}", project.id),
                    "Командный проект",
                    project.title,
                    "Общие условия и согласие второго участника защищены.",
                    ""
                );
            }
        }
        read!(
            "plans",
            "Личные планы",
            self.agendas.get(&id).map_or(0, |a| a.active.len()),
            "Активные планы и черновики доступны по одному. Новые цели — в портрете.",
            "portrait.goals.short_term"
        );
        section = "Итоги";
        read!(
            "peak_cash",
            "Максимум наличных, ₴",
            uah(r.life.peak_cash),
            "Максимум растёт вместе с наличными, не уменьшается задним числом.",
            "cash"
        );
        read!(
            "peak_followers",
            "Максимум подписчиков",
            r.life.peak_followers,
            "Рекорд не уменьшается задним числом.",
            "followers"
        );
        read!(
            "earnings",
            "Получено зарплат, ₴",
            uah(r.life.earned_wages),
            "Начисление в следующие дни оплаты, а не при изменении оклада.",
            "wage"
        );
        read!(
            "spent",
            "Расходы на жизнь, ₴",
            uah(r.life.spent_living),
            "Итог уже оплаченных расходов.",
            "lifestyle"
        );
        read!(
            "postal",
            "Непрочитанные сообщения",
            r.unread().count(),
            "Письма нельзя переписать. Мысль добавит новое сообщение.",
            "whisper"
        );
        read!(
            "posts",
            "Публикации",
            r.life.posts,
            "Итог прошлых действий, не подписчики.",
            "followers"
        );
        read!(
            "history",
            "Хроника, дневник, воспоминания",
            r.diary.len(),
            "Журнал не редактируется. Субъективная память доступна отдельно.",
            "portrait.memories"
        );
        if !r.real {
            section = "Жизнь";
            data!(
                "alive",
                "Жив",
                "bool",
                r.alive,
                0,
                0,
                "Смерть завершает договор и обязательства. Воскрешение их не возвращает."
            );
        }
        fields
    }

    fn ancestors(&self, id: u32) -> BTreeSet<u32> {
        let mut ids = BTreeSet::new();
        let mut todo = vec![id];
        while let Some(id) = todo.pop() {
            if !ids.insert(id) {
                continue;
            }
            if let Some(p) = self.residents.get(&id) {
                todo.extend([p.mother, p.father].into_iter().flatten());
            }
        }
        ids
    }

    pub fn editor_fields(&self, pack: &Pack, ids: &[u32]) -> Result<Vec<Field>> {
        self.check_targets(ids)?;
        let mut out = self.fields(pack, ids[0], ids.len() > 1);
        for &id in ids.iter().skip(1) {
            let row = self
                .fields(pack, id, true)
                .into_iter()
                .map(|f| (f.key.clone(), f.value))
                .collect::<BTreeMap<_, _>>();
            out.retain_mut(|f| {
                let Some(v) = row.get(&f.key) else {
                    return false;
                };
                if !number_eq(v, &f.value) {
                    f.value = Value::Null;
                    f.mixed = true;
                }
                true
            });
        }
        Ok(out)
    }

    pub fn check_edits(&self, pack: &Pack, ids: &[u32], c: &Changes) -> Result<()> {
        ensure!(
            !c.is_empty() && c.len() <= 600 && serde_json::to_vec(c)?.len() <= 200_000,
            "Проверьте размер правки"
        );
        let fields = self.editor_fields(pack, ids)?;
        for (k, v) in c {
            let Some(field) = fields.iter().find(|f| &f.key == k) else {
                bail!("Недоступное или неизвестное свойство: {k}")
            };
            field.verify(v)?;
            ensure!(
                field.mixed
                    || !(number_eq(&field.value, v)
                        || (field.kind == "number"
                            && field.value.is_number()
                            && scalar(&field.value) == scalar(v))),
                "Значение «{}» уже установлено",
                field.label
            );
            if let Some(s) = v.as_str() {
                ensure!(
                    s.trim() == s,
                    "Уберите пробелы в начале и конце «{}»",
                    field.label
                );
            }
        }
        let has = |key: &str| c.contains_key(key);
        ensure!(
            ["cash", "add", "shock"].iter().filter(|k| has(k)).count() <= 1,
            "Выберите один способ изменения наличных"
        );
        ensure!(
            has("gift") == has("tier"),
            "Укажите подарок и качество вместе"
        );
        ensure!(
            has("peer") == has("closeness"),
            "Укажите человека и близость вместе"
        );
        ensure!(
            !(has("memory") && has("portrait.memories")),
            "Либо добавить, либо заменить список воспоминаний"
        );
        if has("meeting") {
            ensure!(
                c.len() == 1
                    && (2..=12).contains(&ids.len())
                    && ids.iter().all(|id| self.residents[id].alive),
                "Встреча — отдельно для 2–12 живых участников"
            );
        }
        if has("alive") {
            ensure!(
                c.len() == 1
                    && ids.iter().all(|id| !self.residents[id].real
                        && self.residents[id].alive != boolean(&c["alive"])),
                "Жизнь — отдельная операция, только для вымышленных людей одного статуса"
            );
        }
        if has("city") {
            ensure!(
                !c.keys().any(|k| !matches!(k.as_str(), "city" | "district")),
                "Переезд выполните отдельно от других изменений"
            );
        }
        for &id in ids {
            let r = &self.residents[&id];
            let target = |k: &str| c.get(k).and_then(Value::as_str);
            if has("add") {
                let sum = r.cash_minor.checked_add(minor(&c["add"]));
                ensure!(
                    minor(&c["add"]) != 0 && sum.is_some_and(|n| uah(n).abs() <= MAX_MONEY),
                    "Проверьте изменение суммы"
                );
            }
            if has("age") || has("sex") {
                let age = c.get("age").map_or(r.age(self.now), num);
                ensure!(
                    !r.real || (14..=100).contains(&age),
                    "Для реального профиля возраст 14–100"
                );
                ensure!(
                    age >= 18 || (r.partner.is_none() && r.pregnant.is_none() && !has("partner")),
                    "Проверьте возраст и семью"
                );
                ensure!(
                    age >= 14 || (r.profession.is_none() && !has("profession")),
                    "Сначала завершите работу"
                );
                ensure!(
                    !has("sex") || (r.pregnant.is_none() && r.children.is_empty()),
                    "Проверьте существующие семейные связи"
                );
                for &child in &r.children {
                    ensure!(
                        self.residents
                            .get(&child)
                            .is_some_and(|x| age >= x.age(self.now) + 14),
                        "Проверьте возраст родителя"
                    );
                }
            }
            if has("age") || has("mother") || has("father") {
                for (k, previous, sex) in [
                    ("mother", r.mother, Sex::Female),
                    ("father", r.father, Sex::Male),
                ] {
                    if let Some(pid) = target(k)
                        .and_then(|s| s.parse::<u32>().ok())
                        .or(previous)
                        .filter(|&x| x != 0)
                    {
                        let Some(p) = self.residents.get(&pid) else {
                            bail!("Неизвестный родитель")
                        };
                        ensure!(
                            pid != id
                                && !self.ancestors(pid).contains(&id)
                                && r.partner.is_none_or(|partner| self
                                    .ancestors(partner)
                                    .is_disjoint(&self.ancestors(pid)))
                                && p.sex == sex
                                && p.age(self.now)
                                    >= c.get("age").map_or(r.age(self.now), num) + 14
                                && r.partner != Some(pid)
                                && !(has("age") && ids.contains(&pid)),
                            "Проверьте родство и разницу в возрасте"
                        );
                    }
                }
            }
            if has("partner") || has("married") {
                ensure!(
                    !r.real && !has("mother") && !has("father") && !has("age"),
                    "Сначала проверьте семью и возраст"
                );
                let new = target("partner")
                    .and_then(|s| s.parse().ok())
                    .or(r.partner)
                    .unwrap_or_default();
                if let Some(old) = r.partner {
                    ensure!(
                        self.residents
                            .get(&old)
                            .is_some_and(|p| p.partner == Some(id) && !p.real),
                        "Нельзя изменить связь без второй стороны"
                    );
                }
                if new != 0 {
                    let Some(p) = self.residents.get(&new) else {
                        bail!("Неизвестный партнёр")
                    };
                    ensure!(
                        r.alive
                            && p.alive
                            && id != new
                            && !p.real
                            && r.age(self.now) >= 18
                            && p.age(self.now) >= 18
                            && p.partner.is_none_or(|x| x == id)
                            && self.ancestors(id).is_disjoint(&self.ancestors(new))
                            && !r.children.contains(&new)
                            && !p.children.contains(&id)
                            && r.mother.is_none_or(|m| Some(m) != p.mother)
                            && r.father.is_none_or(|f| Some(f) != p.father),
                        "Недопустимая пара: проверьте родство, возраст и занятость"
                    );
                } else {
                    ensure!(!has("married"), "Нет партнёра");
                }
            }
            if let Some(peer) = target("peer") {
                ensure!(
                    !has(&format!("relation.{peer}")),
                    "Выберите одно изменение связи"
                );
            }
            if has("city") || has("district") {
                let city = target("city").unwrap_or(&r.city);
                let district = target("district").unwrap_or(&r.district);
                ensure!(
                    pack.city(city)
                        .is_some_and(|c| c.districts.iter().any(|d| d == district))
                        || (city == pack.world.home_city && pack.district(district).is_some()),
                    "Выберите район указанного города"
                );
            }
            if has("home") || has("home_value") {
                let home = c.get("home").map_or(r.owns_home, boolean);
                if home {
                    ensure!(
                        c.get("home_value").map_or(r.home_value_minor, minor) > 0,
                        "Укажите положительную оценку жилья"
                    );
                } else {
                    ensure!(
                        c.get("home_value").is_none_or(|v| minor(v) == 0)
                            && !r.loans.iter().any(|l| l.kind == "mortgage"),
                        "Сначала снимите ипотеку; без жилья нет оценки"
                    );
                }
            }
            if has("permit") || has("permit_days") || has("permit_work") {
                ensure!(!has("citizenship"), "Сначала смените гражданство");
                match target("permit") {
                    Some("") => ensure!(
                        !has("permit_days") && !has("permit_work"),
                        "Срок при отзыве не нужен"
                    ),
                    Some(_) if r.permit.is_none() => ensure!(
                        has("permit_days") && has("permit_work"),
                        "Укажите срок ВНЖ и право работы"
                    ),
                    None => ensure!(r.permit.is_some(), "Укажите страну ВНЖ"),
                    _ => {}
                }
            }
            for loan in &r.loans {
                let n = loan.id;
                if c.get(&format!("loan.{n}")).is_some_and(|v| minor(v) == 0) {
                    ensure!(
                        !has(&format!("apr.{n}")) && !has(&format!("months.{n}")),
                        "Нельзя изменить условия закрываемого долга"
                    );
                }
            }
            for (i, _) in r.visas.iter().enumerate() {
                ensure!(
                    !(c.get(&format!("visa.{i}")).is_some_and(|v| num(v) == 0)
                        && has(&format!("stay.{i}"))),
                    "Отмените срок отзываемой визы"
                );
            }
            if let Some(ill) = target("illness") {
                ensure!(
                    !r.conditions.iter().any(|x| x.kind == ill),
                    "Состояние уже есть"
                );
            }
            if ["profession", "wage", "schedule", "field"]
                .iter()
                .any(|k| has(k))
            {
                let job = target("profession")
                    .or(r.profession.as_deref())
                    .unwrap_or_default();
                if job.is_empty() || job == "unemployed" {
                    ensure!(
                        has("profession") && !has("wage") && !has("field") && !has("schedule"),
                        "Сначала укажите профессию; уход с работы — отдельно"
                    );
                } else {
                    ensure!(
                        !r.deployed
                            && r.alive
                            && r.age(self.now) >= 14
                            && !r.jail_until.is_some_and(|t| t > self.now),
                        "Работа сейчас недоступна"
                    );
                    let freelance = target("schedule").map_or_else(
                        || {
                            r.occupation
                                .as_ref()
                                .is_some_and(|o| o.schedule == WorkSchedule::Freelance)
                        },
                        |s| s == "freelance",
                    );
                    let changed = r.profession.as_deref() != Some(job);
                    let wage = c.get("wage").map_or(r.wage_minor, minor);
                    ensure!(
                        !freelance || ((changed || r.employer.is_none()) && wage == 0),
                        "Заказы требуют нулевого оклада и прекращения договора"
                    );
                    ensure!(
                        !changed
                            || r.profession.as_deref().is_some_and(|p| p != "unemployed")
                            || freelance
                            || wage > 0,
                        "Укажите оклад для нового места работы"
                    );
                    if let Some(b) = r.employer {
                        ensure!(
                            self.businesses
                                .get(&b)
                                .is_some_and(|b| b.open && b.employees.contains_key(&id)),
                            "Несогласованный договор"
                        );
                    }
                }
            }
        }
        Ok(())
    }

    /// Pure deterministic fold for logged edits. All policy and pack checks occur before append.
    pub(super) fn apply_edit(&mut self, t: SimTime, id: u32, c: &Changes) {
        let Some(before) = self.residents.get(&id) else {
            return;
        };
        let text = |k: &str| c.get(k).and_then(Value::as_str);
        let lookup = |k: &str| text(k).and_then(|s| s.parse::<u32>().ok());
        let moved = text("city").is_some_and(|x| x != before.city);
        if moved {
            let city = text("city").unwrap_or_default().to_owned();
            let district = text("district").unwrap_or(&before.district).to_owned();
            self.apply_god(t, id, &GodOp::MoveCity { city, district });
            if let Some(r) = self.residents.get_mut(&id) {
                r.job_since = None;
                r.last_raise = None;
            }
            return;
        }
        let changed =
            text("profession").is_some_and(|x| x != before.profession.as_deref().unwrap_or(""));
        let employer = before.employer;
        let partner = before.partner;
        let parents = [("mother", before.mother), ("father", before.father)];
        if changed {
            self.leave_employer(id);
        } else if let (Some(b), Some(v)) = (employer, c.get("wage")) {
            if let Some(wage) = self
                .businesses
                .get_mut(&b)
                .and_then(|b| b.employees.get_mut(&id))
            {
                *wage = minor(v);
            }
        }
        for (k, prev) in parents {
            if let Some(pid) = lookup(k) {
                if let Some(p) = prev.and_then(|prev| self.residents.get_mut(&prev)) {
                    p.children.retain(|&x| x != id);
                }
                if let Some(p) = self.residents.get_mut(&pid) {
                    if !p.children.contains(&id) {
                        p.children.push(id);
                    }
                }
            }
        }
        if let Some(pid) =
            lookup("partner").or_else(|| c.contains_key("married").then_some(partner).flatten())
        {
            if partner != Some(pid) {
                for p in [Some(id), partner].into_iter().flatten() {
                    if let Some(r) = self.residents.get_mut(&p) {
                        r.marital = if r.marital == Marital::Married {
                            Marital::Divorced
                        } else {
                            Marital::Single
                        };
                        r.partner = None;
                        r.partner_since = None;
                    }
                }
            }
            if pid != 0 {
                for (a, b) in [(id, pid), (pid, id)] {
                    if let Some(r) = self.residents.get_mut(&a) {
                        if r.partner != Some(b) {
                            r.partner_since = Some(t);
                        }
                        r.partner = Some(b);
                        r.marital = if c.get("married").is_some_and(boolean) {
                            Marital::Married
                        } else {
                            Marital::Dating
                        };
                    }
                }
            }
        }
        for (k, v) in c {
            let peer = if k == "closeness" {
                lookup("peer")
            } else {
                k.strip_prefix("relation.").and_then(|s| s.parse().ok())
            };
            if let Some(peer) = peer {
                if let Some(r) = self.residents.get_mut(&peer) {
                    r.relations.insert(id, scalar(v));
                }
                if let Some(r) = self.residents.get_mut(&id) {
                    r.relations.insert(peer, scalar(v));
                }
            }
            let Some((kind, key)) = k.split_once('.') else {
                continue;
            };
            if kind == "follow" {
                if let Ok(peer) = key.parse::<u32>() {
                    let was = self
                        .residents
                        .get(&id)
                        .is_some_and(|r| r.following.contains(&peer));
                    if let Some(target) = self.residents.get_mut(&peer) {
                        if !was && boolean(v) {
                            target.followers = target.followers.saturating_add(1);
                        } else if was && !boolean(v) {
                            target.followers = target.followers.saturating_sub(1);
                        }
                        target.life.peak_followers =
                            target.life.peak_followers.max(target.followers);
                    }
                }
            }
            if matches!(kind, "practice" | "theory" | "error") {
                let mut skill = life::skill(self, id, key, t);
                match kind {
                    "theory" => skill.theory = scalar(v),
                    "practice" => skill.practice = scalar(v),
                    _ => skill.error = scalar(v),
                }
                skill.at = t;
                self.paths
                    .entry(id)
                    .or_default()
                    .skills
                    .insert(key.to_owned(), skill);
            }
            if kind == "habit" {
                self.paths
                    .entry(id)
                    .or_default()
                    .habits
                    .insert(key.to_owned(), scalar(v));
            }
            if matches!(kind, "trust" | "affection" | "respect" | "hurt") {
                if let Ok(peer) = key.parse::<u32>() {
                    let b = self
                        .paths
                        .entry(id)
                        .or_default()
                        .ties
                        .entry(peer)
                        .or_default();
                    match kind {
                        "trust" => b.trust = scalar(v),
                        "respect" => b.respect = scalar(v),
                        "affection" => b.affection = scalar(v),
                        _ => b.hurt = scalar(v),
                    }
                }
            }
            if matches!(kind, "goal" | "next") {
                if let Some(plan) = self
                    .agendas
                    .get_mut(&id)
                    .and_then(|a| a.active.iter_mut().find(|p| Some(p.id) == key.parse().ok()))
                {
                    if kind == "goal" {
                        plan.goal = string(v);
                    } else {
                        plan.next = string(v);
                    }
                }
            }
        }
        if let (Some(kind), Some(tier)) = (
            text("gift"),
            c.get("tier")
                .and_then(|v| serde_json::from_value(v.clone()).ok()),
        ) {
            self.apply_god(
                t,
                id,
                &GodOp::GiveItem {
                    category: kind.to_owned(),
                    tier,
                },
            );
        }
        if let Some(v) = c.get("alive") {
            self.apply_god(
                t,
                id,
                if boolean(v) {
                    &GodOp::Revive
                } else {
                    &GodOp::Kill
                },
            );
            return;
        }
        if let Some(s) = text("memory") {
            self.apply_god(
                t,
                id,
                &GodOp::Memory {
                    text: s.to_owned(),
                    replace: None,
                },
            );
        }
        if let Some(s) = text("whisper") {
            self.apply_god(t, id, &GodOp::Whisper { text: s.to_owned() });
        }
        let Some(r) = self.residents.get_mut(&id) else {
            return;
        };
        if changed {
            r.profession = text("profession")
                .filter(|s| !s.is_empty())
                .map(str::to_owned);
            r.job_since = r.profession.as_ref().map(|_| t);
            r.last_raise = None;
            if r.profession.is_none() || r.profession.as_deref() == Some("unemployed") {
                r.wage_minor = 0;
                r.occupation = None;
            }
        }
        if let Some(v) = c.get("wage") {
            r.wage_minor = minor(v);
        }
        if text("field").is_some() || text("schedule").is_some() {
            let field = text("field").unwrap_or_else(|| life::field(r)).to_owned();
            let schedule = c
                .get("schedule")
                .and_then(|v| serde_json::from_value(v.clone()).ok())
                .or_else(|| r.occupation.as_ref().map(|o| o.schedule))
                .unwrap_or(WorkSchedule::FullTime);
            r.occupation = Some(Occupation { field, schedule });
        }
        if let Some(country) = text("citizenship").filter(|s| *s != r.citizenship) {
            r.citizenship = country.to_owned();
            r.permit = None;
            r.visitor_until = None;
        }
        if let Some(country) = text("permit") {
            if country.is_empty() {
                r.permit = None;
            } else if r.permit.as_ref().is_none_or(|p| p.country != country) {
                let until = r.permit.as_ref().map_or(t, |p| p.until);
                let allows_work = r.permit.as_ref().is_some_and(|p| p.allows_work);
                r.permit = Some(Permit {
                    country: country.to_owned(),
                    path: "god".into(),
                    kind: "granted".into(),
                    since: t,
                    until,
                    allows_work,
                    years_to_citizenship: 0.,
                });
                r.visitor_until = None;
            }
        }
        if let Some(p) = r.permit.as_mut() {
            if let Some(v) = c.get("permit_days") {
                p.until = t.plus_days(num(v) as i64);
            }
            if let Some(v) = c.get("permit_work") {
                p.allows_work = boolean(v);
            }
        }
        if c.keys().any(|k| k.starts_with("portrait.")) {
            let mut portrait = json!(r.portrait.clone().unwrap_or_default());
            for (k, v) in c {
                if let Some(path) = k.strip_prefix("portrait.") {
                    if path == "memories" {
                        portrait["memories"] = v.clone();
                    } else if let Some(slot) =
                        portrait.pointer_mut(&format!("/{}", path.replace('.', "/")))
                    {
                        *slot = v.clone();
                    }
                }
            }
            if let Ok(p) = serde_json::from_value(portrait) {
                r.portrait = Some(p);
            }
        }
        for (k, v) in c {
            match k.as_str() {
                "name" => r.name = string(v),
                "age" if r.age(t) != num(v) => {
                    r.born = t.plus_days(-((num(v) as f64 * 365.25).round() as i64) - 180)
                }
                "sex" => r.sex = if v == "Male" { Sex::Male } else { Sex::Female },
                "lifestyle" => {
                    if let Ok(x) = serde_json::from_value(v.clone()) {
                        r.lifestyle = x;
                    }
                }
                "district" => r.district = string(v),
                "move_plan" => r.move_plan = (!string(v).is_empty()).then(|| string(v)),
                "degree_level" => r.degree_level = num(v) as u8,
                "degree_program" => r.degree_program = string(v),
                "study_months" => {
                    if let Some(s) = &mut r.studying {
                        s.months_left = num(v);
                    }
                }
                "study_cost" => {
                    if let Some(s) = &mut r.studying {
                        s.tuition_month_minor = minor(v);
                    }
                }
                "study_bonus" => {
                    if let Some(s) = &mut r.studying {
                        s.skill_bonus = scalar(v);
                    }
                }
                "health" => r.body.health = scalar(v),
                "energy" => r.body.energy = scalar(v),
                "fitness" => r.body.fitness = scalar(v),
                "appearance" => r.body.appearance = scalar(v),
                "mood" => r.body.mood = scalar(v),
                "openness" => r.traits.openness = scalar(v),
                "conscientiousness" => r.traits.conscientiousness = scalar(v),
                "extraversion" => r.traits.extraversion = scalar(v),
                "agreeableness" => r.traits.agreeableness = scalar(v),
                "neuroticism" => r.traits.neuroticism = scalar(v),
                "fatigue" => self.paths.entry(id).or_default().fatigue = scalar(v),
                "company" => self.paths.entry(id).or_default().company = scalar(v),
                "warmth" => self.paths.entry(id).or_default().warmth = scalar(v),
                "ambition" => self.paths.entry(id).or_default().ambition = scalar(v),
                "skill" => r.skill = scalar(v),
                "cash" => r.cash_minor = minor(v),
                "add" => r.cash_minor = r.cash_minor.saturating_add(minor(v)),
                "shock" => {
                    r.cash_minor -= (r.cash_minor.max(0) as i128 * i128::from(num(v)) / 100) as i64
                }
                "credit" => r.credit = scalar(v),
                "deposit" => r.deposit_minor = minor(v),
                "stipend" => r.stipend = (num(v) > 0).then(|| num(v)),
                "home" => {
                    r.owns_home = boolean(v);
                    if !r.owns_home {
                        r.home_value_minor = 0;
                    }
                }
                "home_value" => r.home_value_minor = minor(v),
                "followers" => r.followers = num(v),
                "family_plan" => {
                    if let Ok(x) = serde_json::from_value(v.clone()) {
                        r.family_plan = x;
                    }
                }
                "mother" => r.mother = lookup(k).filter(|&p| p != 0),
                "father" => r.father = lookup(k).filter(|&p| p != 0),
                "attention" => r.attention = text(k).and_then(|s| s.parse().ok()),
                "observed" => r.observed = Some(boolean(v)),
                "illness" => {
                    if let Some(kind) = crate::health::kind(&string(v)) {
                        r.conditions.push(Condition {
                            kind: kind.id.to_owned(),
                            severity: 1,
                            since: t,
                            chronic: kind.chronic,
                            treated_until: None,
                        });
                    }
                }
                _ => {
                    let Some((kind, key)) = k.split_once('.') else {
                        continue;
                    };
                    if kind == "lang" {
                        r.languages.insert(key.to_owned(), scalar(v));
                        continue;
                    }
                    let Ok(n) = key.parse::<u32>() else { continue };
                    let i = n as usize;
                    match kind {
                        "condition" => {
                            if let Some(x) = r.conditions.get_mut(i) {
                                x.severity = num(v) as u8;
                            }
                        }
                        "visa" => {
                            if let Some(x) = r.visas.get_mut(i) {
                                x.until = t.plus_days(num(v) as i64);
                            }
                        }
                        "stay" => {
                            if let Some(x) = r.visas.get_mut(i) {
                                x.stay_days = num(v);
                            }
                        }
                        "follow" => {
                            if boolean(v) {
                                r.following.insert(n);
                            } else {
                                r.following.remove(&n);
                            }
                        }
                        "item" => {
                            if let Some(x) = r.items.get_mut(i) {
                                if let Ok(tier) = serde_json::from_value(v.clone()) {
                                    x.tier = tier;
                                }
                            }
                        }
                        "property" | "rent" => {
                            if let Some(x) = r.properties.iter_mut().find(|x| x.id == n) {
                                if kind == "rent" {
                                    x.rent_minor = minor(v);
                                } else {
                                    x.value_minor = minor(v);
                                }
                            }
                        }
                        "vehicle" | "condition_car" | "insurance" => {
                            if let Some(x) = r.vehicles.iter_mut().find(|x| x.id == n) {
                                match kind {
                                    "condition_car" => x.condition = scalar(v),
                                    "insurance" => x.insured = boolean(v),
                                    _ => x.value_minor = minor(v),
                                }
                            }
                        }
                        "loan" | "months" | "apr" => {
                            if let Some(x) = r.loans.iter_mut().find(|x| x.id == n) {
                                match kind {
                                    "months" => x.months_left = num(v),
                                    "apr" => x.apr = scalar(v),
                                    _ => x.principal_minor = minor(v),
                                }
                                if x.principal_minor > 0 {
                                    x.payment_minor = crate::bank::annuity(
                                        x.principal_minor,
                                        x.apr,
                                        x.months_left,
                                    );
                                } else {
                                    for x in &mut r.properties {
                                        if x.loan == Some(n) {
                                            x.loan = None;
                                        }
                                    }
                                    for x in &mut r.vehicles {
                                        if x.loan == Some(n) {
                                            x.loan = None;
                                        }
                                    }
                                }
                            }
                        }
                        "work" | "quality" | "remaining" => {
                            if let Some(x) = r
                                .works
                                .iter_mut()
                                .find(|x| x.id == n && x.published.is_none())
                            {
                                match kind {
                                    "work" => x.title = string(v),
                                    "quality" => x.quality = scalar(v),
                                    _ => x.months_left = num(v),
                                }
                            }
                        }
                        _ => {}
                    }
                }
            }
        }
        if c.keys().any(|k| k.starts_with("condition.")) {
            r.conditions.retain(|x| x.severity > 0);
        }
        if c.keys().any(|k| k.starts_with("visa.")) {
            let mut i = 0;
            r.visas.retain(|_| {
                let keep = c.get(&format!("visa.{i}")).is_none_or(|n| num(n) > 0);
                i += 1;
                keep
            });
        }
        if c.keys().any(|k| k.starts_with("loan.")) {
            r.loans.retain(|x| x.principal_minor > 0);
        }
    }
}
