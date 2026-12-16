//! World-scoped service catalogue. A listing is not an application, an account,
//! a grant to read, or proof that a mechanic works. No model or network calls.
use crate::{sim::Sim, time::SimTime};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::sync::LazyLock;

mod accounts;
pub use accounts::PublicAccounts;
mod directory;
mod start;
pub use directory::*;
pub use start::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default, Serialize, Deserialize, clap::ValueEnum)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    #[default]
    Off,
    Modern,
    Calendar,
    Empty,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Deserialize, Serialize, clap::ValueEnum)]
#[serde(rename_all = "lowercase")]
pub enum Language {
    #[default]
    Ru,
    Uk,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Entry {
    key: String,
    name: String,
    aliases: Vec<String>,
    check: String,
    ru: String,
    uk: String,
    since: Option<String>,
    app_id: Option<u64>,
    rename: Option<String>,
    old_name: Option<String>,
    formats: Vec<String>,
    shorts_since: Option<String>,
}

// Built in, reviewed and checked by lab/internet-2027/97-catalog/generate.py.
// Never read data supplied by a page, actor, model, URL or save as a catalogue.
static ENTRIES: LazyLock<Vec<Entry>> = LazyLock::new(|| {
    serde_json::from_str(include_str!("v1.json")).expect("generated catalogue v1")
});

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Eligibility {
    Disabled,
    NoBuiltins,
    UnknownDate,
    TooEarly,
    Candidate,
}

/// A diagnostic for developers. Never serialize this on the public endpoint.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Plan<'a> {
    pub service_key: &'a str,
    pub name: &'a str,
    pub purpose: &'a str,
    pub eligibility: Eligibility,
    pub required_check: &'a str,
    pub format: Option<&'a str>,
}

fn normalize(text: &str) -> String {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

pub fn valid_query(query: Option<&str>) -> bool {
    query.is_none_or(|q| {
        q.len() <= 256
            && !q.trim().is_empty()
            && !q.chars().any(|c| c.is_control() && !c.is_whitespace())
    })
}

fn date_ok(now: SimTime, raw: Option<&str>) -> Eligibility {
    let Some(at) = raw.and_then(SimTime::parse) else {
        return Eligibility::UnknownDate;
    };
    if now < at {
        Eligibility::TooEarly
    } else {
        Eligibility::Candidate
    }
}

impl Entry {
    fn matches(&self, query: Option<&str>) -> Option<bool> {
        let Some(query) = query else {
            return Some(false);
        };
        if self.key == query
            || normalize(&self.name) == query
            || self.aliases.iter().any(|a| normalize(a) == query)
        {
            Some(false)
        } else {
            self.formats
                .iter()
                .any(|a| normalize(a) == query)
                .then_some(true)
        }
    }

    fn plan(&self, mode: Mode, now: SimTime, lang: Language, shorts: bool) -> Plan<'_> {
        let eligibility = match mode {
            Mode::Off => Eligibility::Disabled,
            Mode::Empty => Eligibility::NoBuiltins,
            Mode::Modern => Eligibility::Candidate,
            Mode::Calendar => match date_ok(now, self.since.as_deref()) {
                Eligibility::Candidate if shorts => date_ok(now, self.shorts_since.as_deref()),
                other => other,
            },
        };
        let name = if mode == Mode::Calendar
            && date_ok(now, self.rename.as_deref()) != Eligibility::Candidate
        {
            self.old_name.as_deref().unwrap_or(&self.name)
        } else {
            &self.name
        };
        Plan {
            name,
            service_key: &self.key,
            purpose: match lang {
                Language::Ru => &self.ru,
                Language::Uk => &self.uk,
            },
            eligibility,
            required_check: &self.check,
            format: shorts.then_some("short_video"),
        }
    }
}

/// The host owns the world ID; never derive it from the seed, title or a copied database.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Scope<'a> {
    world_id: &'a str,
    revision: i64,
    now_minute: SimTime,
    mode: Mode,
}

impl<'a> Scope<'a> {
    pub fn current(sim: &Sim, world_id: &'a str) -> Result<Self> {
        ensure!(
            (1..=96).contains(&world_id.len())
                && world_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b)),
            "Неверный ID мира"
        );
        let (revision, now, settings) = sim.store.catalog_stamp()?;
        ensure!(
            (1..=MAX_ID as i64).contains(&revision) && sim.world.now == now,
            "Устаревшая копия мира"
        );
        Ok(Self {
            world_id,
            revision,
            now_minute: now,
            mode: settings_mode(settings.as_deref())?,
        })
    }

    pub fn mode(&self) -> Mode {
        self.mode
    }
    pub fn now(&self) -> SimTime {
        self.now_minute
    }
    pub fn revision(&self) -> i64 {
        self.revision
    }
    pub fn world_id(&self) -> &str {
        self.world_id
    }

    /// For installing adapters or diagnosing omissions. This is not a launch menu.
    pub fn inspect(&self, lang: Language, query: Option<&str>) -> Result<Vec<Plan<'static>>> {
        ensure!(valid_query(query), "Некорректный поисковый запрос");
        let q = query.map(normalize);
        Ok(ENTRIES
            .iter()
            .filter_map(|entry| {
                let shorts = entry.matches(q.as_deref())?;
                Some(entry.plan(self.mode, self.now_minute, lang, shorts))
            })
            .collect())
    }
}

const MAX_ID: u64 = (1 << 53) - 1;

#[cfg(test)]
mod tests;
