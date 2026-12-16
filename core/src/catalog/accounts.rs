//! Small boundary for №81's already-authorized *public* projection. The
//! host must obtain it afresh for the viewer, never from an HTTP parameter.
//! Unknown fields (bio, handle, owner, etc.) are not copied into this view.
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
    app_id: u64,
    status: String,
    visibility: String,
}

impl PublicAccounts {
    /// Resolve only a public, live, still-listed account on №81 initial services.
    /// This route cannot mark a platform's distinctive mechanic as implemented.
    pub fn lookup(
        &self,
        current: &Scope<'_>,
        query: &str,
        account_id: u64,
    ) -> Result<Option<(u64, u64)>> {
        let scope = Scope {
            world_id: &self.world_id,
            revision: self.revision,
            now_minute: self.now_minute,
            mode: current.mode,
        };
        ensure!(scope == *current, "Срез аккаунтов не соответствует миру");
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
            scope,
            apps: &apps,
            accounts: &accounts,
        }
        .account_for(current, query, account_id)
    }
}
