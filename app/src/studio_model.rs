//! Typed boundary between a suggested model response and the studio draft.
//! The response itself never writes to the world or touches a photograph.
pub(crate) mod fill;
use aiworld_core::{sim::Sim, studio::Founder};
use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Creation {
    reply: String,
    person: Option<Value>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Update {
    reply: String,
    changes: serde_json::Map<String, Value>,
}

fn allowed_text(s: &str, n: usize) -> bool {
    s.chars().count() <= n
        && !s.chars().any(|c| {
            (c.is_control() && !matches!(c, '\n' | '\r' | '\t'))
                || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}

fn check_reply(reply: &str) -> Result<()> {
    ensure!(
        !reply.trim().is_empty() && allowed_text(reply, 2400),
        "Нужен короткий текст ответа"
    );
    Ok(())
}

fn check_shape(value: &Value, sample: &Value, path: &str) -> Result<()> {
    let ok = match (value, sample) {
        (Value::Object(v), Value::Object(_)) if path == "languages" => {
            v.len() <= 32 && v.values().all(Value::is_number)
        }
        (Value::Object(v), Value::Object(s)) => {
            ensure!(v.len() == s.len(), "Неполный или неизвестный блок: {path}");
            for (k, s) in s {
                let name = if path.is_empty() {
                    k.clone()
                } else {
                    format!("{path}.{k}")
                };
                check_shape(
                    v.get(k).with_context(|| format!("Нет поля {name}"))?,
                    s,
                    &name,
                )?;
            }
            true
        }
        (Value::String(v), Value::Null) if path == "profession" => allowed_text(v, 120),
        (Value::Null, _) if path == "profession" => true,
        (Value::String(v), Value::String(_)) => allowed_text(
            v,
            if path == "portrait.biography" {
                8000
            } else {
                2000
            },
        ),
        (Value::Array(v), Value::Array(_)) => {
            v.len() <= 24
                && v.iter()
                    .all(|x| x.as_str().is_some_and(|s| allowed_text(s, 500)))
        }
        (Value::Number(_), Value::Number(_)) | (Value::Bool(_), Value::Bool(_)) => true,
        _ => false,
    };
    ensure!(ok, "Неверный тип или объём поля {path}");
    Ok(())
}

pub fn sample(sim: &Sim) -> Value {
    let mut example = serde_json::to_value(sim.blank_founder()).expect("Founder serializes");
    let obj = example.as_object_mut().expect("Founder object");
    obj.remove("id");
    obj.remove("real");
    example["name"] = json!("");
    example["profession"] = Value::Null;
    example["wage"] = json!(0);
    example["body"]
        .as_object_mut()
        .unwrap()
        .remove("appearance");
    example["portrait"]
        .as_object_mut()
        .unwrap()
        .remove("memories");
    example
}

pub fn creation(sim: &Sim, value: Value, id: u32) -> Result<Value> {
    ensure!(
        value.as_object().is_some_and(|o| o.contains_key("person")),
        "Модель не вернула черновик или уточнение"
    );
    let Creation { reply, person } = serde_json::from_value(value)?;
    check_reply(&reply)?;
    let Some(mut person) = person else {
        return Ok(json!({"reply":reply,"person":null}));
    };
    let profile = person
        .as_object_mut()
        .context("Ожидался полный профиль")?
        .remove("occupation");
    check_shape(&person, &sample(sim), "")?;
    let obj = person.as_object_mut().unwrap();
    obj.insert("id".into(), json!(id));
    obj.insert("real".into(), json!(false));
    if let Some(job) = profile.filter(|x| !x.is_null()) {
        obj.insert("occupation".into(), job);
    }
    person["body"]["appearance"] = person["portrait"]["appearance"]["attractiveness"].clone();
    let p: Founder = serde_json::from_value(person)?;
    p.validate(sim)?;
    complete(&p)?;
    Ok(json!({"reply":reply,"person":p}))
}

/// A full model-generated dossier needs content, not just keys or the blank template.
pub fn complete(p: &Founder) -> Result<()> {
    ensure!(
        p.profession.is_some() || p.wage == 0.,
        "Оклад без профессии"
    );
    let x = &p.portrait;
    ensure!(
        p.name != "Новый персонаж"
            && x.biography.trim().chars().count() >= 120
            && x.essence.trim().chars().count() >= 40,
        "Модель не написала биографию или внутренний голос"
    );
    let blocks = [
        &x.headline,
        &x.essence,
        &x.biography,
        &x.appearance.style,
        &x.personality.summary,
        &x.history.childhood,
        &x.daily_life.home,
    ];
    let uniq: std::collections::BTreeSet<_> =
        blocks.iter().map(|s| s.trim().to_lowercase()).collect();
    ensure!(
        uniq.len() == blocks.len()
            && blocks.iter().all(|s| {
                s.split(|c: char| !c.is_alphanumeric())
                    .filter(|w| !w.is_empty())
                    .take(3)
                    .count()
                    >= 3
            }),
        "Блоки досье пустые или повторяют друг друга"
    );
    let fact = |s: &String| s.trim().chars().any(char::is_alphanumeric);
    let details = [
        &x.appearance.build,
        &x.appearance.voice,
        &x.appearance.distinguishing,
        &x.mind.education,
        &x.mind.way_of_thinking,
        &x.personality.temperament,
        &x.history.family,
        &x.history.career,
        &x.daily_life.tastes,
        &x.relationships.friends,
        &x.relationships.love_life,
    ];
    ensure!(
        (40.0..=272.0).contains(&x.appearance.height_cm) && details.into_iter().all(fact),
        "Добавьте содержательные детали внешности, семьи, работы и мышления"
    );
    let lists = [
        &x.mind.talents,
        &x.personality.values,
        &x.personality.flaws,
        &x.history.turning_points,
        &x.daily_life.habits,
        &x.daily_life.hobbies,
        &x.goals.short_term,
        &x.goals.long_term,
    ];
    ensure!(
        lists.into_iter().all(|values| values.iter().any(fact)),
        "Добавьте таланты, ценности, события жизни, привычки и цели"
    );
    Ok(())
}

pub fn edit(
    sim: &Sim,
    person: Founder,
    value: Value,
    locks: &[String],
    scope: Option<&str>,
) -> Result<Value> {
    let Update { reply, mut changes } = serde_json::from_value(value)?;
    check_reply(&reply)?;
    ensure!(changes.len() <= 100, "Слишком много правок");
    let mut card = serde_json::to_value(person)?;
    for (path, v) in &changes {
        let protect = |p: &str| {
            path == p
                || path
                    .strip_prefix(p)
                    .is_some_and(|tail| tail.starts_with('.'))
        };
        ensure!(
            !["id", "real", "portrait.memories", "body.appearance"]
                .into_iter()
                .any(protect)
                && !locks.iter().any(|s| protect(s)
                    || s.strip_prefix(path)
                        .is_some_and(|tail| tail.starts_with('.'))
                    || (path == "portrait.appearance.attractiveness"
                        && matches!(s.as_str(), "body" | "body.appearance")))
                && scope.is_none_or(|s| s == path),
            "Поле защищено или не входит в выбранную правку: {path}"
        );
        if path == "occupation" {
            let profile: Option<aiworld_core::model::Occupation> =
                serde_json::from_value(v.clone())?;
            card["occupation"] = serde_json::to_value(profile)?;
            continue;
        }
        if let Some(k) = path.strip_prefix("languages.") {
            ensure!(
                k.len() == 2 && k.bytes().all(|b| b.is_ascii_lowercase()),
                "Недопустимый код языка"
            );
            ensure!(
                v.as_f64().is_some_and(|n| (0.0..=1.0).contains(&n)),
                "Язык: освоение от 0 до 1"
            );
            card["languages"][k] = v.clone();
            continue;
        }
        let mut parent = &mut card;
        let mut parts = path.split('.').peekable();
        while let Some(key) = parts.next() {
            parent = parent
                .as_object_mut()
                .and_then(|o| o.get_mut(key))
                .with_context(|| format!("Неизвестное поле: {path}"))?;
        }
        ensure!(
            !parent.is_object(),
            "Изменяйте только отдельные поля: {path}"
        );
        check_shape(v, parent, path)?;
        *parent = v.clone();
    }
    if changes.contains_key("portrait.appearance.attractiveness") {
        card["body"]["appearance"] = card["portrait"]["appearance"]["attractiveness"].clone();
    }
    if changes.contains_key("city") && !changes.contains_key("district") {
        let replacement: Founder = serde_json::from_value(card.clone())?;
        ensure!(
            sim.studio_districts()
                .get(&replacement.city)
                .is_some_and(|ds| ds.contains(&replacement.district)),
            "Для нового города нужно явно указать район"
        );
    }
    let p: Founder = serde_json::from_value(card)?;
    p.validate(sim)?;
    // This retains only explicitly supplied keys; no defaults or automatic narrative rewrite.
    changes.retain(|k, _| k != "body.appearance");
    Ok(json!({"reply":reply,"changes":changes}))
}
