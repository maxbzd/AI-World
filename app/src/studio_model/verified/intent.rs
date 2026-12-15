//! Conservative conflict markers. This is not a judgement about a profession:
//! flag an explicit *goal* only if the player gave a conflicting preference.
use super::{Facts, words};
use serde_json::{Value, json};

fn normalize(text: &str) -> String {
    words(text).replace('ё', "е")
}

fn mentions(text: &str, fragments: &[&str]) -> bool {
    fragments.iter().any(|part| text.contains(part))
}

#[derive(Debug, Default, Clone)]
pub(super) struct Intent {
    salaried: bool,
    private: bool,
    noncommercial: bool,
}

impl Intent {
    pub(super) fn parse(message: &str) -> Self {
        let text = normalize(message);
        Self {
            salaried: mentions(
                &text,
                &[
                    "остается в найме",
                    "остаться в найме",
                    "остаться наемн",
                    "остается наемн",
                    "не открывает фирму",
                    "без своего бизнеса",
                    "не хочет открывать",
                    "не делает из этого бизнес",
                ],
            ),
            noncommercial: mentions(
                &text,
                &[
                    "не хочет превращать это в работу",
                    "не превращать хобби в работу",
                    "не хочет зарабатывать на этом",
                    "не хочет монетизировать",
                    "без монетизации",
                ],
            ),
            private: mentions(
                &text,
                &[
                    "непубличн",
                    "без публичности",
                    "не хочет славы",
                    "избегает публичности",
                ],
            ),
        }
    }

    fn conflict(&self, item: &str) -> Option<&'static str> {
        let text = normalize(item);
        if ["не ", "отказаться ", "избежать ", "перестать "]
            .iter()
            .any(|s| text.starts_with(s))
        {
            return None;
        }
        if self.salaried
            && mentions(
                &text,
                &[
                    "открыть фирму",
                    "открыть свой бизнес",
                    "открыть собственн",
                    "основать компанию",
                    "стать предпринимател",
                    "основать стартап",
                    "создать собственную мастерскую",
                    "уйти из найма",
                ],
            )
        {
            return Some("проверьте, совместимо ли это с работой по найму");
        }
        if self.noncommercial
            && mentions(
                &text,
                &[
                    "продать свои работы",
                    "выставить на продажу",
                    "зарабатывать на",
                    "стать профессиональ",
                    "монетизировать",
                ],
            )
        {
            return Some("проверьте, не стало ли личное увлечение работой вопреки описанию");
        }
        if self.private
            && mentions(
                &text,
                &[
                    "стать знаменит",
                    "стать известн",
                    "обрести славу",
                    "набрать миллион подписчиков",
                ],
            )
        {
            return Some("проверьте, совместимо ли это с желанием избегать публичности");
        }
        None
    }
}

impl Facts {
    pub(super) fn attention(&self, person: &Value) -> Vec<Value> {
        let mut attention = vec![];
        let portrait = &person["portrait"];
        // The compact prompt uses zero to denote a number. A real output
        // copied every body marker. Never substitute invented values for it.
        if ["health", "energy", "mood", "fitness"]
            .iter()
            .all(|k| person["body"][*k].as_f64() == Some(0.0))
        {
            attention.push(json!({"path":"body.health","label":"Состояние героя",
                "reason":"здоровье, энергия, настроение и физическая форма равны нулю. Возможно, модель скопировала пустую форму"}));
        }
        for (k, label) in [
            ("short_term", "Ближайшие цели"),
            ("long_term", "Долгосрочные цели"),
        ] {
            if let Some(items) = portrait["goals"][k].as_array() {
                for v in items {
                    if let Some(why) = v.as_str().and_then(|s| self.intent.conflict(s)) {
                        attention.push(json!({"path":format!("portrait.goals.{k}"),"label":label,"reason":why}));
                        break;
                    }
                }
            }
        }
        // Only the conventional intro "Name, N лет..." is a comparison.
        // Historical dates and ages in the rest of the story are not the hero's age.
        if let (Some(name), Some(age)) = (
            self.given.get("name").and_then(Value::as_str),
            self.given.get("age").and_then(Value::as_u64),
        ) {
            for (k, label) in [("headline", "Коротко о герое"), ("biography", "Биография")]
            {
                let Some(line) = portrait[k].as_str() else {
                    continue;
                };
                let Some(start) = line
                    .trim_start()
                    .strip_prefix(name)
                    .and_then(|s| s.strip_prefix(','))
                else {
                    continue;
                };
                let mut words = start.split_whitespace();
                let value = words.next().and_then(|s| s.parse::<u64>().ok());
                let unit = words.next().unwrap_or("").trim_end_matches([',', '.', ';']);
                if !matches!(unit, "год" | "года" | "лет") {
                    continue;
                }
                if value.is_some_and(|v| v != age) {
                    attention.push(json!({"path":format!("portrait.{k}"),"label":label,
                        "reason":"возраст в тексте отличается от заданного"}));
                }
                // Only a direct present-tense introduction about this person.
                // Unknown place names merit a question, not an automatic rewrite.
                if let Some(given) = self.given.get("city").and_then(Value::as_str)
                    && matches!(words.next(), Some("живёт" | "живет"))
                    && words.next() == Some("в")
                    && let Some(place) = words.next()
                    && place.starts_with(char::is_uppercase)
                    && super::city(place.trim_end_matches([',', '.', ';'])).as_deref()
                        != Some(given)
                {
                    attention.push(json!({"path":format!("portrait.{k}"),"label":label,
                        "reason":"сверьте место жительства в тексте с выбранным городом"}));
                }
            }
        }
        attention
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ambition_is_not_an_automatic_problem() {
        let regular = Facts::parse("Инесса, 39 лет. Остаётся в найме, меняет цех.").unwrap();
        let own = Facts::parse("Инесса, 39 лет. Мечтает о мастерской.").unwrap();
        let mut person = json!({"portrait":{"goals":{"long_term":["Переставить столы", "Создать собственную мастерскую"]}}});
        assert_eq!(
            regular.attention(&person)[0]["path"],
            "portrait.goals.long_term"
        );
        assert!(own.attention(&person).is_empty());
        person["portrait"]["goals"]["long_term"] =
            json!(["Улучшить цех", "Не открывать свою фирму"]);
        assert!(regular.attention(&person).is_empty());
        person["portrait"]["biography"] = json!("Инесса, 36 лет, читает романы.");
        assert_eq!(regular.attention(&person)[0]["path"], "portrait.biography");
        person["portrait"]["biography"] = json!("Инесса в 36 лет нашла работу.");
        assert!(regular.attention(&person).is_empty());
    }
    #[test]
    fn zero_body_is_not_a_personality() {
        let f = Facts::default();
        let mut card = json!({"body":{"health":0,"fitness":0,"energy":0,"mood":0}});
        assert_eq!(f.attention(&card)[0]["path"], "body.health");
        card["body"]["health"] = json!(70);
        assert!(f.attention(&card).is_empty());
        assert!(f.attention(&Value::Null).is_empty());
    }
    #[test]
    fn city_in_intro_is_not_a_relative_or_a_past_city() {
        let f = Facts::parse("Денис, 38 лет. Город: Киев").unwrap();
        for (phrase, warn) in [
            ("Денис, 38 лет, живёт в Берлине.", true),
            ("Денис, 38 лет, живет в Париже, ловит рыбу.", true),
            ("Денис, 38 лет, живёт в Киеве, на Подоле.", false),
            ("Денис, 38 лет, жил в Берлине.", false),
            ("Денис, 38 лет. Его брат живёт в Берлине.", false),
            ("Денис, 38 лет, живёт в квартире.", false),
        ] {
            let p = json!({"portrait":{"biography":phrase}});
            assert_eq!(!f.attention(&p).is_empty(), warn, "{phrase}");
        }
    }
    #[test]
    fn a_hobby_can_remain_a_hobby() {
        let f = Facts::parse("Лепит из глины без монетизации.").unwrap();
        let mut p = json!({"portrait":{"goals":{"short_term":["Научиться лепить чашки","Выставить на продажу вазы"]}}});
        assert_eq!(f.attention(&p)[0]["path"], "portrait.goals.short_term");
        assert!(Facts::default().attention(&p).is_empty());
        p["portrait"]["goals"]["short_term"] = json!(["Не выставить на продажу вазы"]);
        assert!(f.attention(&p).is_empty());
    }
    #[test]
    fn private_hobbies() {
        let f = Facts::parse("Непубличная работа. Фотографирует для себя.").unwrap();
        let p = json!({"portrait":{"goals":{"short_term":["Набрать миллион подписчиков"]}}});
        assert_eq!(f.attention(&p)[0]["path"], "portrait.goals.short_term");
    }
}
