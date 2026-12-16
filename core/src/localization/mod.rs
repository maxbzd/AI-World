//! №114: a *reader's aid* for a text already authorized by the caller.
//! No inference from names, place of residence, interface locale or topic.
//! No database, contacts, network, LLM, writes or edits of source objects.
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[cfg(test)]
#[path = "../../../lab/internet-2027/114-localization/facts.rs"]
mod facts;
mod phrasebook;
#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Language {
    Ru,
    Uk,
    Pl,
}
impl Language {
    const ALL: [Self; 3] = [Self::Ru, Self::Uk, Self::Pl];
    fn index(self) -> usize {
        match self {
            Self::Ru => 0,
            Self::Uk => 1,
            Self::Pl => 2,
        }
    }
    pub fn code(self) -> &'static str {
        ["ru", "uk", "pl"][self.index()]
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Region {
    Kyiv,
    Warsaw,
}

impl Region {
    fn from_text(place: &str) -> Option<Self> {
        match place {
            "kyiv" | "Kyiv" | "Киев" | "Київ" | "Kijów" => Some(Self::Kyiv),
            "warsaw" | "Warsaw" | "Варшава" | "Warszawa" => Some(Self::Warsaw),
            _ => None,
        }
    }
}

const OPEN: [&str; 3] = [
    "Мастерская открыта",
    "Майстерня відкрита",
    "Pracownia jest otwarta",
];
const NOT_OPEN: [&str; 3] = [
    "Мастерская не открыта",
    "Майстерня не відкрита",
    "Pracownia nie jest otwarta",
];
const PRICE: [&str; 3] = ["Цена", "Ціна", "Cena"];

#[derive(Debug)]
enum Family<'a> {
    Unknown,
    Fixed([&'static str; 3]),
    City([&'static str; 3], &'a str),
    Notice {
        place: &'a str,
        name: &'a str,
        open: bool,
        price: &'a str,
        clear: bool,
    },
}

#[derive(Debug)]
pub struct Reading<'a> {
    languages: Vec<Language>,
    region: Option<Region>,
    family: Family<'a>,
}

#[derive(Debug, PartialEq, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum Translation {
    Unavailable,
    Unsupported,
    AlreadyInLanguage,
    AmbiguousPrice,
    Translated {
        target: Language,
        text: String,
        provider: &'static str,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Risk {
    /// Comparison does not establish that the person actually saw or understood anything.
    Lower,
    Higher,
    Unknown,
}

fn has_clear_price(price: &str) -> bool {
    let Some((number, unit)) = price.split_once(' ') else {
        return false;
    };
    if !matches!(unit, "₴" | "zł" | "UAH" | "PLN") {
        return false;
    }
    let digits = |v: &str| !v.is_empty() && v.len() <= 9 && v.bytes().all(|b| b.is_ascii_digit());
    match number.split_once([',', '.']) {
        Some((whole, fraction)) => digits(whole) && digits(fraction) && fraction.len() <= 2,
        None => digits(number),
    }
}

/// Full-match notice syntax, not a bag of words. Name and price are
/// opaque slices: no transliteration, rounding, conversion or currency guess.
fn notice(text: &str) -> Option<Reading<'_>> {
    let (place, rest) = text.split_once(" · ")?;
    let region = Region::from_text(place)?;
    let (name, rest) = rest.split_once(": ")?;
    // Do not treat a qualifying phrase ("Не правда что: …") as a
    // person's name. This intentionally rejects some legitimate names.
    if name.is_empty()
        || name.len() > 120
        || name.split(' ').count() > 2
        || name.split([' ', '-', '’', '\'', 'ʼ']).any(|piece| {
            !piece.starts_with(char::is_uppercase)
                || !piece.chars().all(char::is_alphabetic)
                || matches!(
                    piece.to_lowercase().as_str(),
                    "не" | "нет" | "ні" | "nie" | "czy" | "если" | "якщо" | "jeśli"
                )
        })
    {
        return None;
    }
    let (clause, rest) = rest.split_once(". ")?;
    let (label, price) = rest.split_once(": ")?;
    if price.len() > 40
        || !price.starts_with(|c: char| c.is_ascii_digit())
        || !price
            .chars()
            .all(|c| c.is_ascii_digit() || " .,₴złUAHPLN".contains(c))
    {
        return None;
    }
    let (first, open) = Language::ALL.into_iter().find_map(|l| {
        let i = l.index();
        if clause == OPEN[i] {
            Some((l, true))
        } else if clause == NOT_OPEN[i] {
            Some((l, false))
        } else {
            None
        }
    })?;
    let second = Language::ALL
        .into_iter()
        .find(|l| PRICE[l.index()] == label)?;
    let mut langs = vec![first];
    if second != first {
        langs.push(second);
    }
    Some(Reading::new(
        langs,
        Some(region),
        Family::Notice {
            place,
            name,
            open,
            price,
            clear: has_clear_price(price),
        },
    ))
}

pub fn analyze(text: &str) -> Reading<'_> {
    if text.len() <= 2048 {
        if let Some(reading) = phrasebook::parse(text).or_else(|| notice(text)) {
            return reading;
        }
    }
    Reading::new(Vec::new(), None, Family::Unknown)
}

impl<'a> Reading<'a> {
    fn new(languages: Vec<Language>, region: Option<Region>, family: Family<'a>) -> Self {
        Self {
            languages,
            region,
            family,
        }
    }
    pub fn languages(&self) -> &[Language] {
        &self.languages
    }
    pub fn region(&self) -> Option<Region> {
        self.region
    }
    pub fn ambiguous_price(&self) -> bool {
        matches!(self.family, Family::Notice { clear: false, .. })
    }
    pub fn rule(&self) -> &'static str {
        match self.family {
            Family::Fixed(_) => "fixed",
            Family::City(_, _) => "city",
            Family::Notice { .. } => "notice",
            Family::Unknown => "unknown",
        }
    }
    pub fn risk(&self, skills: &BTreeMap<String, f32>) -> Risk {
        if self.languages.is_empty() {
            return Risk::Unknown;
        }
        let mut risk = Risk::Lower;
        for lang in &self.languages {
            match skills.get(lang.code()) {
                Some(value) if (0.0..=1.0).contains(value) => {
                    if *value < 0.6 {
                        return Risk::Higher;
                    }
                }
                _ => risk = Risk::Unknown,
            }
        }
        risk
    }

    /// The host must check the exact request, world and source again before
    /// calling. No caller should infer a read or payment from this value.
    pub fn translate(&self, target: Language, available: bool) -> Translation {
        if !available {
            return Translation::Unavailable;
        }
        if self.ambiguous_price() {
            return Translation::AmbiguousPrice;
        }
        if self.languages == [target] {
            return Translation::AlreadyInLanguage;
        }
        let i = target.index();
        let text = match &self.family {
            Family::Fixed(words) => words[i].to_string(),
            Family::City(words, place) => words[i].replace("{}", place),
            Family::Notice {
                place,
                name,
                open,
                price,
                ..
            } => {
                let statement = if *open { OPEN[i] } else { NOT_OPEN[i] };
                format!("{place} · {name}: {statement}. {}: {price}", PRICE[i])
            }
            Family::Unknown => return Translation::Unsupported,
        };
        Translation::Translated {
            target,
            text,
            provider: "r6-phrasebook-v1",
        }
    }
}
