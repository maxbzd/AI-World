//! Explicit service contracts, not a prompt interpreter.
use aiworld_core::{life::SUBJECTS, model::Activity};
use serde::Serialize;
use std::collections::BTreeSet;

pub const FEE: i64 = 1500;

#[derive(Clone, Debug, Serialize, Default)]
pub struct Goal {
    pub title: String,
    pub practice: Vec<String>,
    pub gear: Option<String>,
    pub place: Option<String>,
    pub joint: bool,
    pub fee: bool,
    pub post: bool,
    pub native: Option<(Activity, i64)>,
    pub prototype: bool,
    pub missing: Option<String>,
}
fn label(s: &str, max: usize) -> bool {
    s.chars().count() <= max
        && s.chars().any(char::is_alphabetic)
        && s.chars().all(|c| c.is_alphanumeric() || " -’'".contains(c))
}
impl Goal {
    pub fn read(text: &str) -> Self {
        Self::parse(text).unwrap_or_else(|why| Self {
            missing: Some(why),
            ..Default::default()
        })
    }
    fn parse(text: &str) -> Result<Self, String> {
        if text.len() > 1024 || text.chars().any(char::is_control) {
            return Err("Формат или длина".into());
        }
        let s = text.trim().to_lowercase();
        let short = s.trim_end_matches(['.', '!']).trim_start_matches("хочу ");
        let native = match short {
            "отдохнуть" | "расслабиться" => Some((Activity::Relax, 30)),
            "поспать" | "выспаться" => Some((Activity::Sleep, 480)),
            "размяться" | "сделать зарядку" => {
                Some((Activity::Exercise, 15))
            }
            _ => None,
        };
        if native.is_some() {
            return Ok(Self {
                native,
                ..Default::default()
            });
        }
        let (title, parts) = text
            .split_once(':')
            .ok_or("Нужны тема и проверяемые условия через двоеточие")?;
        let mut g = Self {
            title: title.trim().into(),
            ..Default::default()
        };
        if !label(&g.title, 50) {
            return Err("Неясная или слишком длинная тема".into());
        }
        if g.title.to_lowercase() == "проба" {
            if !label(parts.trim(), 50) {
                return Err("Нужна тема пробы".into());
            }
            g.prototype = true;
            g.title = parts.trim().into();
            return Ok(g);
        }
        for part in parts.split(';') {
            let p = part.trim().to_lowercase();
            match p.as_str() {
                "общий черновик" if !g.joint => g.joint = true,
                "гонорар" if !g.fee => g.fee = true,
                "анонс" if !g.post => g.post = true,
                "купить наушники" | "купить камеру" | "купить смартфон" if g.gear.is_none() => {
                    g.gear = Some(
                        match p.as_str() {
                            "купить наушники" => "headphones",
                            "купить камеру" => "camera",
                            _ => "smartphone",
                        }
                        .into(),
                    )
                }
                _ if p.starts_with("встреча у ")
                    && g.place.is_none()
                    && label(&p["встреча у ".len()..], 40) =>
                {
                    g.place = Some(p["встреча ".len()..].into())
                }
                _ if p.starts_with("практика ") && g.practice.len() < 3 => {
                    let name = &p["практика ".len()..];
                    let key = SUBJECTS
                        .iter()
                        .find(|(k, ru, _)| *k == name || ru.to_lowercase() == name)
                        .ok_or_else(|| format!("Нет практики: {name}"))?
                        .0
                        .to_string();
                    if g.practice.contains(&key) {
                        return Err("Повтор навыка".into());
                    }
                    g.practice.push(key);
                }
                _ => return Err(format!("Неизвестное или повторное условие: {p}")),
            }
        }
        if (g.fee || g.place.is_some()) && !g.joint {
            return Err("Нужен общий черновик с соавтором".into());
        }
        Ok(g)
    }
    pub fn needs(&self) -> BTreeSet<String> {
        let mut out: BTreeSet<_> = self.practice.iter().chain(&self.gear).cloned().collect();
        for (flag, key) in [
            (self.joint, "joint"),
            (self.place.is_some(), "meet"),
            (self.fee, "fee"),
            (self.post, "post"),
            (self.prototype, "prototype"),
            (self.missing.is_some(), "impossible"),
        ] {
            if flag {
                out.insert(key.into());
            }
        }
        if let Some((a, _)) = self.native {
            out.insert(format!("{a:?}").to_lowercase());
        }
        out
    }
    /// Explain exactly what the runner will count, including the difference
    /// between a learning session and the user's hoped-for skill gain.
    pub fn contract(&self) -> serde_json::Value {
        let mut doc = serde_json::json!(self);
        let mut criteria = serde_json::Map::new();
        for tag in self.needs() {
            let condition = match tag.as_str() {
                "impossible" => "Невыполнимо по этим условиям; уточните цель",
                "joint" => {
                    "Согласие приглашённого и по 120 минут работы обоих в одном завершённом черновике"
                }
                "meet" => "В назначенный срок пришли оба; для общего дела нужен этот же соавтор",
                "fee" => "Один перевод соавтору после черновика, обе суммы по 1500 коп.",
                "post" => "Запись анонса по теме после остальных условий; отклик не гарантирован",
                "prototype" => "Успешная проба своей карточки до стадии Prototype",
                "camera" | "headphones" | "smartphone" => {
                    "Получена вещь, списана ровно цена из квитанции"
                }
                "sleep" | "relax" | "exercise" => "Состоялось занятие заявленной длительности",
                _ => "Штатная сессия практики на 90 минут, без обещания роста навыка",
            };
            criteria.insert(tag, condition.into());
        }
        doc["criteria"] = criteria.into();
        doc["owner"] = 1.into();
        if self.joint {
            doc["candidates"] = serde_json::json!(crate::engine::CONTACTS);
        }
        doc
    }
    pub fn announcement(&self) -> String {
        format!(
            "Тема: «{}». {}",
            self.title,
            if self.joint {
                "Общий черновик готов."
            } else {
                "Приглашаю обсудить."
            }
        )
    }
    pub fn brief(&self) -> String {
        let skills = if self.practice.is_empty() {
            "не нужна".to_owned()
        } else {
            self.practice.join(", ")
        };
        format!(
            "Сверим две части на примере. Практика: {skills}. Материал: {}. Место: {}.",
            self.gear.as_deref().unwrap_or("текст"),
            self.place.as_deref().unwrap_or("переписка")
        )
    }
}
