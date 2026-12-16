use super::*;
use std::collections::BTreeSet;

/// Supplied in-process by a trusted host, NOT deserializable from a request.
/// Only include applications actually authorized for this viewer. The host
/// verifies each distinct scenario for this app/version (not a self-declared
/// capability). Passing an empty slice is the safe default on standalone R6.
#[derive(Clone, Debug)]
pub struct AllowedApp<'a> {
    pub app_id: u64,
    pub service_key: &'a str,
    pub version: u64,
    pub status: &'a str,
    pub name: &'a str,
    pub capabilities: &'a [&'a str],
    pub checked: &'a [&'a str],
}

/// Account fields must come from an authorized projection. No owner inference
/// from a handle, title, resident ID or post. No second account store.
#[derive(Clone, Debug)]
pub struct AllowedAccount {
    pub account_id: u64,
    pub app_id: u64,
}

/// Construct on every lookup AFTER the rights check and for the active
/// viewer only. Never cache across viewers, revisions or screen transitions.
pub struct Projection<'a> {
    pub scope: Scope<'a>,
    pub apps: &'a [AllowedApp<'a>],
    pub accounts: &'a [AllowedAccount],
}

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Destination<'a> {
    pub app_id: u64,
    pub service_key: &'a str,
    pub name: &'a str,
    pub version: u64,
    pub purpose: &'a str,
    pub format: Option<&'a str>,
    pub actions: [&'static str; 1],
}

#[derive(Debug, Serialize)]
pub struct Shelf<'a> {
    #[serde(flatten)]
    pub scope: Scope<'a>,
    pub language: Language,
    pub simulation: bool,
    pub notice: &'static str,
    pub apps: Vec<Destination<'a>>,
}

fn valid_id(id: u64) -> bool {
    (1..=MAX_ID).contains(&id)
}

impl<'a> Projection<'a> {
    fn validate(&self, current: &Scope<'_>) -> Result<()> {
        ensure!(
            current == &self.scope,
            "Каталог другого мира или устаревшая проекция"
        );
        let mut ids = BTreeSet::new();
        let mut keys = BTreeSet::new();
        for a in self.apps {
            ensure!(
                valid_id(a.app_id)
                    && valid_id(a.version)
                    && ids.insert(a.app_id)
                    && keys.insert(a.service_key),
                "Неоднозначная ссылка приложения"
            );
            let expected = ENTRIES.iter().find(|item| item.key == a.service_key);
            ensure!(
                match expected {
                    Some(rule) => rule
                        .app_id
                        .map_or((9..(1_u64 << 52)).contains(&a.app_id), |id| a.app_id == id),
                    None => a.app_id > 7,
                },
                "Подмена ключа площадки"
            );
        }
        let mut account_ids = BTreeSet::new();
        for a in self.accounts {
            ensure!(
                valid_id(a.account_id)
                    && ids.contains(&a.app_id)
                    && account_ids.insert(a.account_id),
                "Неоднозначная ссылка аккаунта"
            );
        }
        Ok(())
    }

    /// Resolve an explicit account within its application. Never pick the
    /// owner's first account. Does not grant a right to read posts or operate
    /// the service: the host must confirm those separately at use time.
    pub fn account_for(
        &self,
        current: &Scope<'_>,
        query: &str,
        account_id: u64,
    ) -> Result<Option<(u64, u64)>> {
        self.validate(current)?;
        let Some(plan) = current
            .inspect(Language::Ru, Some(query))?
            .into_iter()
            .find(|p| p.eligibility == Eligibility::Candidate)
        else {
            return Ok(None);
        };
        let Some(app) = self.apps.iter().find(|a| {
            a.service_key == plan.service_key
                && a.status == "live"
                && plan.format.is_none_or(|f| a.capabilities.contains(&f))
        }) else {
            return Ok(None);
        };
        Ok(self
            .accounts
            .iter()
            .find(|a| a.app_id == app.app_id && a.account_id == account_id)
            .map(|a| (a.app_id, a.account_id)))
    }

    pub fn shelf(
        &self,
        current: &Scope<'_>,
        lang: Language,
        query: Option<&str>,
    ) -> Result<Shelf<'a>> {
        self.validate(current)?;
        ensure!(valid_query(query), "Некорректный запрос");
        let q = query.map(normalize);
        let mut apps = Vec::new();
        for a in self.apps {
            if current.mode == Mode::Off || a.status != "live" || a.capabilities.is_empty() {
                continue;
            }
            let (name, purpose, format) =
                if let Some(rule) = ENTRIES.iter().find(|e| e.key == a.service_key) {
                    let Some(shorts) = rule.matches(q.as_deref()) else {
                        continue;
                    };
                    let p = rule.plan(current.mode, current.now_minute, lang, shorts);
                    if p.eligibility != Eligibility::Candidate
                        || !a.checked.contains(&p.required_check)
                        || (shorts
                            && (!a.capabilities.contains(&"short_video")
                                || !a.checked.contains(&"channel_shorts")))
                    {
                        continue;
                    }
                    (p.name, p.purpose, p.format)
                } else {
                    // №92 product references, not titles. Same-title products remain distinct.
                    if a.app_id <= 1 << 52
                        || a.service_key != format!("work_{}", a.app_id)
                        || !a.checked.contains(&"resident_product")
                        || a.name.trim().is_empty()
                        || a.name.chars().count() > 60
                        || a.name.chars().any(char::is_control)
                        || q.as_deref()
                            .is_some_and(|s| s != normalize(a.name) && s != a.service_key)
                    {
                        continue;
                    }
                    (
                        a.name,
                        match lang {
                            Language::Ru => "Приложение жителя",
                            Language::Uk => "Застосунок мешканця",
                        },
                        None,
                    )
                };
            apps.push(Destination {
                app_id: a.app_id,
                service_key: a.service_key,
                name,
                version: a.version,
                purpose,
                format,
                actions: ["open"],
            });
        }
        apps.sort_unstable_by_key(|a| a.app_id);
        Ok(Shelf {
            scope: self.scope.clone(),
            language: lang,
            simulation: true,
            notice: match lang {
                Language::Ru => "Симуляция. Все действия остаются в игре.",
                Language::Uk => "Симуляція. Усі дії залишаються в грі.",
            },
            apps,
        })
    }
}
