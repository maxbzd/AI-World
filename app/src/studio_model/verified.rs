//! Optional, conservative extraction. Only recognise a small, visible language
//! of literal facts. Never use a number just because it was the last one.
mod intent;
use super::*;
use serde_json::Map;

/// Only errors constructed here may be shown in the UI. Never expose the
/// provider error body or even an arbitrary provider-supplied field name.
#[derive(Debug)]
pub(crate) struct Dispute(String);

impl std::fmt::Display for Dispute {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}
impl std::error::Error for Dispute {}

pub(crate) fn dispute(e: anyhow::Error) -> anyhow::Error {
    Dispute(e.to_string()).into()
}

/// A successful HTTP request can still be an incomplete dossier. Avoid
/// exposing serde's English field dump or a blank root path to the player.
pub(crate) fn explain(error: anyhow::Error) -> anyhow::Error {
    if error.is::<serde_json::Error>()
        || error.to_string().trim() == "Неполный или неизвестный блок:"
    {
        anyhow::anyhow!(
            "Модель прислала неполную анкету или нарушила формат полей. Вместо добавления фрагмента попробуйте другую модель или уточните описание."
        )
    } else {
        error
    }
}

#[derive(Clone, Debug, Default)]
pub(crate) struct Facts {
    given: Map<String, Value>,
    schedule: Option<String>,
    intent: intent::Intent,
}

const AGE: &str = "Укажите один возраст целым числом от 0 до 120, например «Возраст: 46».";
const MONEY: &str = "Уточните суммы в гривнах: «Наличные: 5000 грн; оклад: 9000 грн». Разные валюты не складываются.";

fn words(s: &str) -> String {
    s.to_lowercase()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

// Consume only an initial instruction. A negation or a second action is
// deliberately not stripped. Keep the original case for names.
fn instruction(s: &str) -> &str {
    let Some((verb, rest)) = s.split_once(char::is_whitespace) else {
        return s;
    };
    match words(verb).as_str() {
        "поменяй" | "измени" | "исправь" | "сделай" | "поставь" | "укажи" | "запиши" | "смени"
        | "обнови" | "внеси" | "задай" => rest.trim(),
        _ => s,
    }
}

fn age(s: &str) -> Result<u32> {
    let raw = words(s);
    let mut s = instruction(raw.trim_end_matches(['.', '!', ' ']));
    for prefix in ["только ", "сейчас "] {
        s = s.strip_prefix(prefix).unwrap_or(s);
    }
    for prefix in ["возраст:", "возраст. ", "возраст ", "ей ", "ему "] {
        if let Some(t) = s.strip_prefix(prefix) {
            s = t;
            break;
        }
    }
    s = s.trim_start();
    s = s.strip_prefix("на ").unwrap_or(s);
    for suffix in [", пожалуйста", ", больше ничего не менять"] {
        s = s.strip_suffix(suffix).unwrap_or(s);
    }
    let number = |t: &str| -> Result<u32> {
        let mut value = t.trim();
        for unit in [" лет", " год", " года"] {
            value = value.strip_suffix(unit).unwrap_or(value);
        }
        ensure!(
            !value.is_empty() && value.bytes().all(|c| c.is_ascii_digit()),
            AGE
        );
        value.parse::<u32>().ok().filter(|v| *v <= 120).context(AGE)
    };
    for correction in [
        ", то есть нет, ",
        ", нет, ",
        ". нет, поправка: ",
        ", поправка: ",
        ". поправка: ",
    ] {
        if let Some((old, new)) = s.split_once(correction) {
            number(old)?;
            return number(new);
        }
    }
    number(s)
}

fn foreign(raw: &str) -> bool {
    raw.contains(['€', '$'])
        || raw.split(|c: char| !c.is_alphabetic()).any(|word| {
            matches!(
                word,
                "евро"
                    | "eur"
                    | "usd"
                    | "gbp"
                    | "pln"
                    | "доллар"
                    | "доллара"
                    | "долларов"
                    | "злотый"
                    | "злотых"
                    | "фунт"
                    | "фунта"
                    | "фунтов"
            )
        })
}

fn money(s: &str) -> Result<u64> {
    let raw = words(s);
    // Only explicit arithmetic on non-negative integer UAH amounts.
    // Do not infer exchange rates or combine two unrelated amounts.
    let mut terms = raw.split('+');
    let first = amount(terms.next().context(MONEY)?)?;
    terms.try_fold(first, |sum, item| {
        sum.checked_add(amount(item)?)
            .filter(|v| *v <= 10_000_000_000)
            .context(MONEY)
    })
}

fn amount(input: &str) -> Result<u64> {
    let mut input = input.trim().trim_end_matches('.');
    for unit in [" гривен", " гривны", " грн", " ₴", " uah"] {
        if let Some(value) = input.strip_suffix(unit) {
            input = value;
            break;
        }
    }
    ensure!(
        !input.is_empty() && input.bytes().all(|c| c.is_ascii_digit() || c == b' '),
        MONEY
    );
    if input.contains(' ') {
        let mut parts = input.split(' ');
        ensure!(
            (1..=3).contains(&parts.next().unwrap().len()) && parts.all(|p| p.len() == 3),
            MONEY
        );
    }
    input
        .replace(' ', "")
        .parse::<u64>()
        .ok()
        .filter(|v| *v <= 10_000_000_000)
        .context(MONEY)
}

fn name_ok(s: &str) -> bool {
    let parts: Vec<_> = s.split_whitespace().collect();
    (1..=4).contains(&parts.len())
        && !parts
            .iter()
            .any(|word| matches!(words(word).as_str(), "нет" | "или" | "не" | "либо" | "и"))
        && parts.iter().all(|word| {
            word.chars().next().is_some_and(char::is_uppercase)
                && word
                    .chars()
                    .all(|c| c.is_alphabetic() || matches!(c, '-' | '\'' | '’'))
        })
}

fn pick(text: &str, pairs: &[(&str, &str)]) -> Option<String> {
    let key = words(text);
    pairs
        .iter()
        .find(|(s, _)| *s == key)
        .map(|(_, id)| id.to_string())
}

fn city(text: &str) -> Option<String> {
    pick(
        text,
        &[
            ("киев", "kyiv"),
            ("києві", "kyiv"),
            ("киеве", "kyiv"),
            ("львов", "lviv"),
            ("львове", "lviv"),
            ("берлин", "berlin"),
            ("берлине", "berlin"),
            ("варшава", "warsaw"),
            ("варшаве", "warsaw"),
            ("прага", "prague"),
            ("праге", "prague"),
            ("лондон", "london"),
            ("лондоне", "london"),
        ],
    )
}

impl Facts {
    fn add(&mut self, key: &str, value: Value) -> Result<()> {
        ensure!(
            self.given.get(key).is_none_or(|v| v == &value),
            "Для «{key}» указаны разные значения. Оставьте одно."
        );
        self.given.insert(key.into(), value);
        Ok(())
    }

    pub(crate) fn parse(message: &str) -> Result<Self> {
        let mut f = Self {
            intent: intent::Intent::parse(message),
            ..Default::default()
        };
        let message = message.trim();
        let raw = words(message);
        let fx = foreign(&raw);
        let label = "итог в гривнах:";
        ensure!(!fx || raw.matches(label).count() == 1, MONEY);
        let mut title = None;
        // Join explicit spoken corrections only; do not search the whole
        // biography for the last number. Preserve original case for names.
        let normalized = message
            .replace(". Нет, поправка: ", ", нет, ")
            .replace(". нет, поправка: ", ", нет, ")
            .replace(". Поправка: ", ", поправка: ");
        let message = normalized.as_str();
        // “Марта Лис, 29 лет, ...”. Do not decide which of several people was meant.
        if let Some((name, rest)) = message.split_once(',') {
            let name = name.trim();
            let start = rest.trim().split(['.', ';', '\n']).next().unwrap_or("");
            if name_ok(name) && start.starts_with(|c: char| c.is_ascii_digit()) {
                let mut parts = start.split(',');
                let first = parts.next().unwrap_or("");
                let phrase = match parts.next().map(words).as_deref() {
                    Some("нет" | "то есть нет") => {
                        age(first)?;
                        parts.next().context(AGE)?
                    }
                    Some(t) if t.starts_with("поправка:") => start,
                    Some(t)
                        if t.starts_with(|c: char| c.is_ascii_digit()) || t.starts_with("или ") =>
                    {
                        anyhow::bail!(AGE)
                    }
                    _ => first,
                };
                // A second number or competing correction is not a final answer.
                ensure!(
                    !parts.any(|t| {
                        let t = words(t);
                        t.starts_with(|c: char| c.is_ascii_digit())
                            || matches!(t.as_str(), "нет" | "то есть нет")
                    }),
                    AGE
                );
                f.add("name", json!(name))?;
                f.add("age", json!(age(phrase)?))?;
            }
        }
        // Full labels start a clause. Never truncate a fraction into a different amount.
        let lines: Vec<char> = message.chars().collect();
        ensure!(
            !lines
                .windows(3)
                .any(|c| c[0].is_ascii_digit() && c[1] == '.' && c[2].is_ascii_digit()),
            "Укажите возраст и суммы целыми числами."
        );
        for clause in message.split(['.', ';', '\n']) {
            let clause = clause.trim();
            let lower = words(clause);
            if matches!(
                lower.as_str(),
                "не работает" | "временно не работает" | "без работы"
            ) {
                f.add("profession", Value::Null)?;
            }
            if let Some(location) = lower
                .strip_prefix("живёт в ")
                .or_else(|| lower.strip_prefix("живет в "))
                && let Some(id) = city(location.split(',').next().unwrap_or(""))
            {
                f.add("city", json!(id))?;
            }
            let Some((key, value)) = clause.split_once(':') else {
                continue;
            };
            let key = words(key);
            let value = value.trim();
            match key.as_str() {
                "имя" => {
                    ensure!(name_ok(value), "Уточните имя одного героя.");
                    f.add("name", json!(value))?;
                }
                "возраст" => f.add("age", json!(age(value)?))?,
                "пол" => f.add(
                    "sex",
                    json!(
                        pick(
                            value,
                            &[
                                ("женский", "female"),
                                ("мужской", "male"),
                                ("female", "female"),
                                ("male", "male")
                            ]
                        )
                        .context("Уточните поле «Пол».")?
                    ),
                )?,
                // A foreign wallet may be followed by an explicit UAH equivalent.
                // A separate UAH amount must still match that total exactly.
                "наличные" | "на руках" if fx && foreign(&words(value)) => {}
                "наличные" | "на руках" | "итог в гривнах" => {
                    f.add("cash", json!(money(value)?))?
                }
                "оклад" | "зарплата" => f.add("wage", json!(money(value)?))?,
                "город" => {
                    f.add("city", json!(city(value).unwrap_or_else(|| words(value))))?
                }
                "район" => f.add("district", json!(words(value)))?,
                "профессия" => {
                    ensure!(
                        !value.is_empty() && !words(value).contains(" или "),
                        "Уточните одну профессию."
                    );
                    title = Some(value);
                    let job = pick(
                        value,
                        &[
                            ("инженер", "engineer"),
                            ("повар", "cook"),
                            ("учитель", "teacher"),
                            ("медсестра", "nurse"),
                            ("бухгалтер", "accountant"),
                            ("курьер", "courier"),
                            ("водитель", "driver"),
                            ("врач", "doctor"),
                            ("кассир", "cashier"),
                        ],
                    );
                    let profession = if matches!(words(value).as_str(), "нет" | "без работы")
                    {
                        Value::Null
                    } else {
                        json!(job.as_deref().unwrap_or(value))
                    };
                    f.add("profession", profession)?;
                }
                "график" => {
                    let s = pick(
                        value,
                        &[
                            ("смены", "shifts"),
                            ("сменный", "shifts"),
                            ("2/2", "shifts"),
                            ("полный день", "full_time"),
                            ("неполный день", "part_time"),
                            ("заказы", "freelance"),
                            ("фриланс", "freelance"),
                        ],
                    )
                    .context("График: смены, полный день, неполный день или заказы?")?;
                    ensure!(
                        f.schedule.as_ref().is_none_or(|t| *t == s),
                        "Уточните один график."
                    );
                    f.schedule = Some(s);
                }
                _ => {}
            }
        }
        if fx {
            // Explicit UAH total after a comma, e.g., “200 евро, итог в гривнах: 8 000 грн”.
            let target = raw
                .split_once(label)
                .context(MONEY)?
                .1
                .split(['.', ';'])
                .next()
                .context(MONEY)?;
            f.add("cash", json!(money(target.trim())?))?;
        }
        if let Some(title) = title
            && f.schedule.is_some()
            && !f.given["profession"].is_null()
        {
            // A catalogue ID cannot carry an occupation override. Retain the
            // player's actual title as a free job with an explicit schedule.
            f.given.insert("profession".into(), json!(title));
        }
        if f.given.get("profession").is_some_and(Value::is_null)
            || f.schedule.as_deref() == Some("freelance")
        {
            ensure!(
                f.given.get("wage").is_none_or(|w| *w == 0),
                "При работе по заказам или без работы оклада нет. Уточните форму занятости."
            );
        }
        ensure!(
            !(f.schedule.is_some() && f.given.get("profession").is_some_and(Value::is_null)),
            "Уточните, к какой работе относится график."
        );
        Ok(f)
    }
}

// Optional fields are omitted from the model schema, not filled with made-up
// biography. Strings and vectors here are empty on blank_founder().
const OPTIONAL: &[(&str, &[&str])] = &[
    ("appearance", &["eyes", "face", "hair", "skin"]),
    ("daily_life", &["wardrobe"]),
    ("history", &["education_path"]),
    ("mind", &["learning_style"]),
    (
        "personality",
        &["dreams", "fears", "humor", "quirks", "speech_style"],
    ),
    ("relationships", &["family_members"]),
];

impl Facts {
    pub(crate) fn check_menu(&self, context: &Value) -> Result<()> {
        if let Some(city) = self.given.get("city").and_then(Value::as_str) {
            let areas = context["cities"]
                .get(city)
                .and_then(Value::as_array)
                .context("Уточните город: такого города нет в этом мире.")?;
            if let Some(area) = self.given.get("district") {
                ensure!(
                    areas.contains(area),
                    "Район не найден в выбранном городе. Укажите код района."
                );
            }
        }
        if self.schedule.is_some()
            && let Some(job) = self.given.get("profession").and_then(Value::as_str)
        {
            ensure!(
                context["jobs"].get(job).is_none(),
                "Для своего графика укажите название работы, а не код профессии."
            );
            ensure!(
                self.given
                    .get("age")
                    .and_then(Value::as_u64)
                    .is_none_or(|n| n >= 18),
                "Работа со своим графиком доступна с 18 лет. Уточните занятость."
            );
        }
        Ok(())
    }

    /// Strip gameside defaults from the writing prompt; the engine still
    /// reconstructs the original strict contract and checks it in full.
    pub(crate) fn prompt(&self, context: &Value) -> Value {
        let mut ctx = context.clone();
        ctx["jobs"] = json!(
            context["jobs"]
                .as_object()
                .unwrap()
                .keys()
                .collect::<Vec<_>>()
        );
        ctx["fields"] = json!(
            context["fields"]
                .as_array()
                .unwrap()
                .iter()
                .map(|f| &f[0])
                .collect::<Vec<_>>()
        );
        if let Some(id) = self.given.get("city").and_then(Value::as_str)
            && let Some(districts) = context["cities"].get(id)
        {
            ctx["cities"] = json!({id:districts});
        }
        let sample = &mut ctx["sample"];
        for (block, optional) in OPTIONAL {
            for k in *optional {
                sample["portrait"][*block]
                    .as_object_mut()
                    .unwrap()
                    .remove(*k);
            }
        }
        sample["portrait"]
            .as_object_mut()
            .unwrap()
            .remove("secrets");
        fn markers(t: &mut Value) {
            match t {
                Value::Object(map) => {
                    for child in map.values_mut() {
                        markers(child);
                    }
                }
                Value::Bool(_) => *t = json!(false),
                Value::Number(_) => *t = json!(0),
                Value::String(_) => *t = json!(""),
                Value::Array(_) => *t = json!([""]),
                _ => {}
            }
        }
        markers(sample);
        sample["sex"] = json!("female|male");
        sample["lifestyle"] = json!("budget|standard|premium");
        sample["languages"] = json!({"ru":1});
        for key in self.given.keys() {
            sample.as_object_mut().unwrap().remove(key);
        }
        if self.given.get("profession").is_some_and(Value::is_null)
            || self.schedule.as_deref() == Some("freelance")
        {
            sample.as_object_mut().unwrap().remove("wage");
        }
        if let Some(title) = self.given.get("profession").and_then(Value::as_str)
            && context["jobs"].get(title).is_none()
        {
            sample["occupation"] = json!({"field":"", "schedule": self.schedule.as_deref().unwrap_or("full_time|part_time|shifts|freelance")});
        }
        ctx["fixed"] = json!(self.given);
        ctx["schedule"] = json!(self.schedule);
        ctx["instructions"] = json!(
            "fixed и schedule заданы игроком. Игра добавит fixed. Верни person по sample: только ключи этой формы, типы буквально; строки заполни, в списках нужны конкретные детали на русском. Для свободного занятия обязательно occupation с одним полем field из fields и графиком schedule. Не превращай обычную работу, семью и увлечения в бизнес или публичность. В biography не менее 160 знаков; essence от первого лица не короче 50 знаков; headline, style, summary, childhood, home минимум по 4 слова. Придумай мотив и живую деталь, не переписывай описание."
        );
        ctx
    }

    /// Never silently overwrite an explicit contradiction. Restore optional
    /// layout and literal anchors *before* looking for structurally absent paths.
    pub(crate) fn restore(&self, proposal: &mut Value, shape: &Value) -> Result<()> {
        let Some(card) = proposal.get_mut("person").and_then(Value::as_object_mut) else {
            return Ok(());
        };
        for (key, given) in &self.given {
            let agrees = card.get(key).is_none_or(|v| {
                v == given || (v.is_number() && given.is_number() && v.as_f64() == given.as_f64())
            });
            let label = match key.as_str() {
                "age" => "Возраст",
                "name" => "Имя",
                "cash" => "Наличные",
                "wage" => "Оклад",
                "city" => "Город",
                "district" => "Район",
                "profession" => "Профессия",
                "sex" => "Пол",
                _ => "Описание",
            };
            ensure!(
                agrees,
                "Модель изменила заданное поле «{label}». Уточните описание."
            );
            card.insert(key.clone(), given.clone());
        }
        if let Some(schedule) = &self.schedule {
            let job = card
                .get_mut("occupation")
                .and_then(Value::as_object_mut)
                .context("Для заданного графика нужно свободное название и рабочий навык.")?;
            ensure!(
                job.get("schedule").is_none_or(|s| s == schedule),
                "Модель изменила график."
            );
            job.insert("schedule".into(), json!(schedule));
        }
        if card.get("profession").is_some_and(Value::is_null)
            || card
                .get("occupation")
                .is_some_and(|v| v["schedule"] == "freelance")
        {
            card.entry("wage").or_insert(json!(0));
        }
        if let Some(p) = card.get_mut("portrait").and_then(Value::as_object_mut) {
            p.entry("secrets").or_insert(json!([]));
            for (group, keys) in OPTIONAL {
                if let Some(fields) = p.get_mut(*group).and_then(Value::as_object_mut) {
                    for key in *keys {
                        let v = &shape["portrait"][*group][*key];
                        if v == "" || v.as_array().is_some_and(Vec::is_empty) {
                            fields.entry(*key).or_insert_with(|| v.clone());
                        }
                    }
                }
            }
        }
        Ok(())
    }

    pub(crate) fn annotate(&self, result: &mut Value) {
        let mut given: Vec<&str> = self.given.keys().map(String::as_str).collect();
        if self.schedule.is_some() {
            given.push("occupation.schedule");
        }
        result["facts"] = json!(given);
        result["attention"] = json!(self.attention(&result["person"]));
    }
}

pub(crate) fn literal_edit(message: &str, scope: Option<&str>) -> Result<Option<Value>> {
    let lower = words(message);
    let input = message.trim().trim_end_matches(['.', '!']).trim();
    let normalized = words(input);
    let typed = scope.or_else(|| {
        (lower.contains("только возраст") || lower.starts_with("возраст:")).then_some("age")
    });
    let Some(path) = typed else { return Ok(None) };
    let requested = match path {
        "age" => json!(age(message)?),
        "cash" | "wage" => {
            let amount = instruction(&normalized);
            let (labels, suffix): (&[&str], &str) = if path == "cash" {
                (
                    &["наличные", "сумма на руках", "сумму на руках", "на руках"],
                    " в поле наличных",
                )
            } else {
                (
                    &["оклад", "зарплата", "зарплату", "месячную зарплату"],
                    " в поле оклада",
                )
            };
            let value = labels
                .iter()
                .find_map(|name| {
                    let tail = amount.strip_prefix(name)?;
                    tail.strip_prefix(':').or_else(|| tail.strip_prefix(' '))
                })
                .map(|v| v.trim().strip_prefix("должно быть ").unwrap_or(v.trim()))
                .or_else(|| amount.strip_suffix(suffix))
                .unwrap_or(amount);
            json!(money(value)?)
        }
        "name" => {
            let value = instruction(input);
            let new = value
                .strip_prefix("Имя:")
                .or_else(|| value.strip_prefix("имя:"))
                .or_else(|| value.strip_prefix("имя на "))
                .or_else(|| value.strip_prefix("Пусть её зовут "))
                .or_else(|| value.strip_prefix("Пусть его зовут "))
                .or_else(|| value.strip_prefix("Переименуй в «")?.strip_suffix('»'))
                .unwrap_or(value)
                .trim();
            ensure!(name_ok(new), "Укажите одно имя в формате «Имя: Вера Лис».");
            json!(new)
        }
        "portrait.appearance.height_cm" => {
            let body = instruction(&normalized);
            let h = body
                .strip_prefix("рост:")
                .or_else(|| body.strip_prefix("рост "))
                .unwrap_or(body)
                .trim();
            let h = h.strip_suffix(" см").unwrap_or(h);
            ensure!(
                h.bytes().all(|c| c.is_ascii_digit()),
                "Укажите рост целым числом сантиметров."
            );
            let n = h
                .parse::<u32>()
                .ok()
                .filter(|v| (40..=272).contains(v))
                .context("Укажите рост в см от 40 до 272.")?;
            json!(n)
        }
        _ => return Ok(None),
    };
    Ok(Some(
        json!({"reply":"Значение из вашего описания. Проверьте перед применением.","changes":{(path):requested}}),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_age_only() {
        for s in [
            "36, нет, 46",
            "Только возраст. 36, то есть нет, 46 лет.",
            "Ей 36 лет. Нет, поправка: 46.",
        ] {
            assert_eq!(age(s).unwrap(), 46);
        }
        for s in [
            "36, 46",
            "36 или 46",
            "36.5",
            "-1",
            "121",
            "ей 36, брату 46",
            "не ставь 46",
            "46, оклад 3000",
        ] {
            assert!(age(s).is_err(), "{s}");
        }
    }

    #[test]
    fn contradictory_inputs() {
        for s in [
            "Имя: Ира; имя: Марта",
            "Возраст: 32; возраст: 36",
            "Ира, 32 или 36 лет.",
            "Наличные: 50 евро и 400 грн.",
            "Оклад: 5000. График: заказы",
            "Наличные: 7.90 грн",
        ] {
            assert!(Facts::parse(s).is_err(), "{s}");
        }
    }

    #[test]
    fn typed_literal_edits() {
        for (scope, msg, expected) in [
            ("cash", "Наличные: 3200 грн", json!(3200)),
            ("name", "Имя: Мира Свет", json!("Мира Свет")),
            ("age", "Только возраст: 46", json!(46)),
        ] {
            let edit = literal_edit(msg, Some(scope)).unwrap().unwrap();
            assert_eq!(edit["changes"], json!({(scope):expected}));
        }
        assert!(literal_edit("Оклад: 7000", Some("cash")).is_err());
        assert!(literal_edit("Сделай имя короче", Some("name")).is_err());
    }

    #[test]
    fn spoken_correction_and_city_in_narrative() {
        for msg in [
            "Вера, 36 лет. Нет, поправка: 46. Была в Европе.",
            "Вера, 36, нет, 46 лет, чинит велосипеды.",
            "Возраст: 36. Нет, поправка: 46. Имя: Вера.",
        ] {
            let f = Facts::parse(msg).unwrap();
            assert_eq!(f.given["age"], 46);
            assert_eq!(f.given["name"], "Вера");
        }
        for msg in [
            "Вера, 31, 32 года.",
            "Вера, 36, нет, 46, нет, 42.",
            "Возраст: 36, нет, 46, 47.",
            "Имя: Вера Или Соня.",
        ] {
            assert!(Facts::parse(msg).is_err(), "{msg}");
        }
    }

    #[test]
    fn explicit_uah_and_arithmetic() {
        for msg in [
            "Наличные: 2 000 грн + 34 грн.",
            "Наличные: 2034.",
            "На руках 50 евро, итог в гривнах: 2 034 грн. Живёт в Киеве.",
        ] {
            assert_eq!(Facts::parse(msg).unwrap().given["cash"], 2034);
        }
        for msg in [
            "Наличные: 22 2 грн.",
            "Наличные: 2.50 грн.",
            "Наличные: 10 000 000 000 грн + 1 грн.",
            "Везёт 2 евро. Итог в гривнах: 22. Итог в гривнах: 24.",
            "Наличные: 10 USD + 2 грн.",
            "Наличные: -4100 грн.",
        ] {
            assert!(Facts::parse(msg).is_err(), "{msg}");
        }
    }

    #[test]
    fn location_belongs_to_the_subject() {
        for msg in [
            "Вера Лис, 34 года. Брат живёт в Киеве.",
            "Не живёт в Киеве. Любит старый двор.",
        ] {
            assert!(Facts::parse(msg).unwrap().given.get("city").is_none());
        }
        let totals =
            Facts::parse("Наличные: 12 евро и 40 гривен; итог в гривнах: 520 грн").unwrap();
        assert_eq!(totals.given["cash"], 520);
        assert!(Facts::parse("Оклад: 12 евро; итог в гривнах: 520").is_err());
    }

    #[test]
    fn literal_grammar_is_not_a_suffix_search() {
        for (path, query, want) in [
            ("age", "Смени только возраст на 88", json!(88)),
            ("wage", "Поменяй зарплату 12 800 грн", json!(12800)),
            (
                "name",
                "Обнови имя на Елизавета Луговая",
                json!("Елизавета Луговая"),
            ),
            (
                "portrait.appearance.height_cm",
                "Укажи рост 172 см",
                json!(172),
            ),
        ] {
            let response = literal_edit(query, Some(path)).unwrap().unwrap();
            assert_eq!(response["changes"][path], want);
        }
        for (path, query) in [
            ("cash", "Не укажи сумму на руках 130"),
            ("wage", "внеси 90 грн в поле наличных"),
            ("age", "Возраст 35 и имя Луиза"),
            ("portrait.appearance.height_cm", "Рост: +190 см"),
        ] {
            assert!(literal_edit(query, Some(path)).is_err(), "{path} {query}");
        }
    }

    #[test]
    fn menu_and_explicit_schedule() {
        let menu = json!({"cities":{"kyiv":["podilskyi"]},"jobs":{"engineer":"Engineer"}});
        for msg in [
            "Город: Киев. Район: mitte.",
            "Город: Варшава.",
            "Профессия: engineer. График: смены.",
            "Возраст: 10. Профессия: редактор. График: смены.",
        ] {
            assert!(
                Facts::parse(msg).unwrap().check_menu(&menu).is_err(),
                "{msg}"
            );
        }
        let f = Facts::parse("Профессия: инженер. График: смены. Оклад: 9900 грн.").unwrap();
        f.check_menu(&menu).unwrap();
        assert_eq!(f.given["profession"], "инженер");
        assert_eq!(f.schedule.as_deref(), Some("shifts"));
    }

    #[test]
    fn fixed_is_not_an_override() {
        let f = Facts::parse("Вера Лис, 32 года. Наличные: 200 грн.").unwrap();
        let mut v = json!({"person":{"name":"Вера Лин","age":32}});
        assert!(f.restore(&mut v, &json!({})).is_err());
        let mut v = json!({"person":{"age":32,"cash":200.0}});
        f.restore(&mut v, &json!({})).unwrap();
        assert_eq!(v["person"]["name"], "Вера Лис");
        assert_eq!(v["person"]["cash"], 200);
    }
}
