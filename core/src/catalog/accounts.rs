//! Small boundary for №81's already-authorized *public* projection. The
//! host must obtain it afresh for the viewer, never from an HTTP parameter.
//! Unknown fields (bio, owner, etc.) are not copied into this view.
use super::*;

#[derive(Deserialize)]
pub struct PublicAccounts {
    world_id: String,
    now_minute: SimTime,
    revision: i64,
    apps: Vec<App>,
    accounts: Vec<Account>,
}

#[derive(Deserialize)]
struct App {
    app_id: u64,
    service_key: String,
    version: u64,
    owner_kind: String,
    status: String,
    name: String,
    capabilities: Vec<String>,
}

#[derive(Deserialize)]
struct Account {
    account_id: u64,
    handle: String,
    app_id: u64,
    status: String,
    visibility: String,
}

// Same namespace as №81 Details::normalized. No fuzzy matching of handles.
fn normalized(raw: &str) -> Option<String> {
    let s = raw.trim();
    let s = s.strip_prefix('@').unwrap_or(s);
    ((1..=32).contains(&s.len())
        && s.bytes().any(|b| b.is_ascii_alphanumeric())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b)))
    .then(|| s.to_ascii_lowercase())
}

impl PublicAccounts {
    fn ensure_current(&self, current: &Scope<'_>) -> Result<()> {
        ensure!(
            self.world_id == current.world_id
                && self.now_minute == current.now_minute
                && self.revision == current.revision,
            "Срез аккаунтов не соответствует миру"
        );
        Ok(())
    }

    /// Search without already knowing an ID. A handle is only a selector
    /// inside one service. Follow the returned stable IDs, never the string.
    pub fn find(
        &self,
        current: &Scope<'_>,
        query: &str,
        handle: &str,
    ) -> Result<Option<(u64, u64)>> {
        self.ensure_current(current)?;
        let Some(handle) = normalized(handle) else {
            return Ok(None);
        };
        let Some(rule) = current
            .inspect(Language::Ru, Some(query))?
            .into_iter()
            .find(|r| r.eligibility == Eligibility::Candidate)
        else {
            return Ok(None);
        };
        let Some(app) = self
            .apps
            .iter()
            .find(|a| a.service_key == rule.service_key && (1..=7).contains(&a.app_id))
        else {
            return Ok(None);
        };
        let mut hits = self.accounts.iter().filter(|a| {
            a.app_id == app.app_id
                && a.visibility == "public"
                && a.status == "live"
                && normalized(&a.handle).as_ref() == Some(&handle)
        });
        let Some(hit) = hits.next() else {
            return Ok(None);
        };
        ensure!(
            hits.next().is_none(),
            "Неоднозначный адрес в одной площадке"
        );
        self.lookup(current, query, hit.account_id)
    }

    /// Resolve only a public, live, still-listed account on №81 initial services.
    /// This route cannot mark a platform's distinctive mechanic as implemented.
    pub fn lookup(
        &self,
        current: &Scope<'_>,
        query: &str,
        account_id: u64,
    ) -> Result<Option<(u64, u64)>> {
        self.ensure_current(current)?;
        let mut seen = std::collections::BTreeSet::new();
        for row in &self.accounts {
            ensure!(seen.insert(row.account_id), "Повторный номер аккаунта");
        }
        let selected = self
            .apps
            .iter()
            .filter(|a| (1..=7).contains(&a.app_id))
            .collect::<Vec<_>>();
        let caps = selected
            .iter()
            .map(|a| {
                a.capabilities
                    .iter()
                    .map(String::as_str)
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        let mut apps = Vec::new();
        for (app, capabilities) in selected.into_iter().zip(&caps) {
            ensure!(
                app.owner_kind == "system",
                "Неверный владелец встроенной площадки"
            );
            apps.push(AllowedApp {
                app_id: app.app_id,
                service_key: &app.service_key,
                version: app.version,
                status: &app.status,
                name: &app.name,
                capabilities,
                checked: &[],
            });
        }
        let accounts = self
            .accounts
            .iter()
            .filter(|a| {
                (1..=7).contains(&a.app_id) && a.status == "live" && a.visibility == "public"
            })
            .map(|a| AllowedAccount {
                app_id: a.app_id,
                account_id: a.account_id,
            })
            .collect::<Vec<_>>();
        Projection {
            scope: current.clone(),
            apps: &apps,
            accounts: &accounts,
        }
        .account_for(current, query, account_id)
    }
}
