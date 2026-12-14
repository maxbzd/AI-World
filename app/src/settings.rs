//! The user's settings: API keys (several per service), which models play, and the custom models.
//! Session mode skips the settings file. The local API returns only masked key metadata.

use aiworld_core::llm::ProviderConfig;
use anyhow::{Context, Result, bail};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::path::Path;

/// Storage limit per service. Multiple keys can share one provider quota.
pub const MAX_KEYS: usize = 50;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Custom {
    pub name: String,
    #[serde(default)]
    pub title: String,
    pub base_url: String,
    pub model: String,
    #[serde(default = "d_rpm")]
    pub rpm: u32,
    #[serde(default = "d_max_tokens")]
    pub max_tokens: u32,
}
fn d_rpm() -> u32 {
    10
}
fn d_max_tokens() -> u32 {
    3000
}

#[derive(Clone, Serialize, Deserialize)]
pub struct Settings {
    /// Manual writer only. Never serialized or passed to the automatic minds' key table.
    #[serde(skip)]
    pub sandbase_key: String,
    /// Key slot (`GROQ_API_KEY`, `GROQ_API_KEY_2`, ...) to the key.
    #[serde(default)]
    pub keys: HashMap<String, String>,
    /// `mock` (residents are played by the built-in simple rules, no models, free) or `models`.
    #[serde(default = "d_mode")]
    pub mode: String,
    /// Models chosen by the user. `None`: every free model of every service that has a key.
    #[serde(default)]
    pub enabled: Option<Vec<String>>,
    /// Paid models are never used unless this is on.
    #[serde(default)]
    pub paid_ok: bool,
    /// Narrow consent in a temporary session. Never restored from settings.json.
    #[serde(skip)]
    pub mistral_credits: bool,
    #[serde(default)]
    pub cloudflare_account_id: String,
    /// How many weekly reflections are asked of the models at the same time.
    #[serde(default = "d_parallel")]
    pub parallel: usize,
    #[serde(default)]
    pub allow_lookup: bool,
    #[serde(default)]
    pub routes: std::collections::BTreeMap<String, String>,
    #[serde(default)]
    pub custom: Vec<Custom>,
    /// `app`: its own window (Edge or Chrome without tabs); `browser`: a tab of the default browser.
    #[serde(default = "d_browser")]
    pub browser: String,
    /// The program closes itself this many minutes after the last window is gone and no run is going.
    #[serde(default = "d_idle")]
    pub idle_minutes: u64,
    /// Ask GitHub once a day whether there is a newer version.
    #[serde(default = "yes")]
    pub check_updates: bool,
}
fn d_mode() -> String {
    "mock".into()
}
fn d_parallel() -> usize {
    5
}
fn d_browser() -> String {
    "app".into()
}
fn d_idle() -> u64 {
    10
}
fn yes() -> bool {
    true
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            allow_lookup: false,
            routes: Default::default(),
            keys: HashMap::new(),
            sandbase_key: String::new(),
            mode: d_mode(),
            enabled: None,
            paid_ok: false,
            mistral_credits: false,
            cloudflare_account_id: String::new(),
            parallel: d_parallel(),
            custom: vec![],
            browser: d_browser(),
            idle_minutes: d_idle(),
            check_updates: true,
        }
    }
}

impl Settings {
    pub fn load(path: &Path) -> Settings {
        let mut s: Settings = std::fs::read_to_string(path).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default();
        // Never promote a manually added disk entry to a session credential.
        s.keys.retain(|name, _| split_slot(name).0 != crate::sandbase::SLOT);
        s
    }

    pub fn save(&self, path: &Path) -> Result<()> {
        if let Some(d) = path.parent() {
            std::fs::create_dir_all(d)?;
        }
        let tmp = path.with_extension("json.tmp");
        std::fs::write(&tmp, serde_json::to_vec_pretty(self)?)?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = std::fs::set_permissions(&tmp, std::fs::Permissions::from_mode(0o600));
        }
        std::fs::rename(&tmp, path).with_context(|| format!("saving {}", path.display()))
    }

    pub fn key(&self, slot: &str) -> &str {
        self.keys.get(slot).map(|s| s.trim()).unwrap_or("")
    }
}

/// What the program knows about a service besides what `providers.toml` says.
pub(crate) struct Info {
    pub id: &'static str,
    pub tier: &'static str,
    pub env: &'static str,
    pub title: &'static str,
    pub url: &'static str,
    pub note: &'static str,
}

pub(crate) const SERVICES: &[Info] = &[
    Info { id: "Groq", tier: "Квота", env: "GROQ_API_KEY", title: "Groq", url: "https://console.groq.com/keys", note: "На Free квота общая для организации. Проверьте лимиты запросов и токенов в консоли." },
    Info { id: "Google", tier: "Квота", env: "GOOGLE_API_KEY", title: "Google AI Studio (Gemini)", url: "https://aistudio.google.com/apikey", note: "Ключи одного проекта могут использовать общую квоту." },
    Info { id: "Mistral", tier: "Кредиты API", env: "MISTRAL_API_KEY", title: "Mistral AI", url: "https://console.mistral.ai/api-keys", note: "Free не включает API. Убедитесь, что у вас есть кредиты и оплата сверх квоты отключена. Иначе возможны списания." },
    Info { id: "Kitani", tier: "Квота", env: "KITANI_API_KEY", title: "Kitani", url: "https://kitani.ai/dashboard/api-keys", note: "Free после подтверждения почты. Общий лимит 20 запросов в минуту и 200 в сутки по UTC. Используйте аккаунт без платного баланса. Независимые узлы могут видеть запросы и ответы." },
    Info { id: "Cloudflare", tier: "Квота", env: "CLOUDFLARE_API_KEY", title: "Cloudflare Workers AI", url: "https://developers.cloudflare.com/workers-ai/get-started/rest-api/", note: "На Workers Free доступно 10 000 нейронов в день. Нужен токен Workers AI для указанного аккаунта. На Paid превышение оплачивается." },
    Info { id: "Vercel", tier: "Квота", env: "VERCEL_AI_API_KEY", title: "Vercel AI Gateway", url: "https://vercel.com/d?to=%2F%5Bteam%5D%2F~%2Fai-gateway%2Fapi-keys", note: "Ежемесячные кредиты на Free. Используйте ключ AI Gateway команды без купленных кредитов." },
    Info { id: "Cerebras", tier: "Пробный", env: "CEREBRAS_API_KEY", title: "Cerebras", url: "https://cloud.cerebras.ai/", note: "Пробные 5 $ на 30 дней для новых аккаунтов после проверки способа оплаты. Без ежемесячного продления." },
    Info { id: "Coarena", tier: "Проверить тариф", env: "COARENA_API_KEY", title: "Coarena", url: "https://coarena.ai", note: "Проверьте доступность моделей и условия бесплатной квоты в кабинете." },
    Info { id: "OpenRouter", tier: "Квота", env: "OPENROUTER_API_KEY", title: "OpenRouter", url: "https://openrouter.ai/keys", note: "Без баланса работают только модели с пометкой :free, около 50 запросов в сутки на весь аккаунт." },
    Info { id: "Cohere", tier: "Пробный", env: "COHERE_API_KEY", title: "Cohere", url: "https://dashboard.cohere.com/api-keys", note: "Пробный ключ: около 20 запросов в минуту и 1000 в месяц." },
    Info { id: "ZAI", tier: "Квота", env: "ZAI_API_KEY", title: "Z.AI (GLM)", url: "https://z.ai", note: "GLM-4.7-Flash и GLM-4.5-Flash указаны в тарифах как бесплатные." },
    Info { id: "AnyModel", tier: "Проверить тариф", env: "ANYMODEL_API_KEY", title: "AnyModel", url: "https://anymodel.org", note: "Используются ТОЛЬКО бесплатные модели (am/…). Платные этого сервиса в программу не подключены." },
    Info { id: "CrowLLM", tier: "Квота", env: "CROWLLM_API_KEY", title: "CrowLLM", url: "https://crowllm.com", note: "Бесплатные модели с суффиксом :free — 10 запросов в минуту на ключ. Остальные платные." },
    Info { id: "Numes", tier: "Проверить тариф", env: "NUMES_API_KEY", title: "Numes", url: "https://numes.ai", note: "Выбраны только модели :free. Проверьте доступность и условия в кабинете." },
    Info { id: "Pollinations", tier: "Платный", env: "POLLINATIONS_API_KEY", title: "Pollinations", url: "https://pollinations.ai", note: "Расход идёт в условных «pollen»; баланс по ключу не виден, будьте осторожны с объёмом." },
    Info { id: "AgentRouter", tier: "Платный", env: "AGENTROUTER_API_KEY", title: "AgentRouter", url: "https://agentrouter.org", note: "Сайт за защитой от ботов; может не принимать это приложение." },
    Info { id: "OneAIAPIKey", tier: "Платный", env: "ONEAIAPIKEY_API_KEY", title: "OneAIAPIKey", url: "https://oneaiapikey.com", note: "Нужна платная подписка." },
];

/// `GROQ_API_KEY_2` -> (`GROQ_API_KEY`, 2); a name without a suffix is key number 1.
pub fn split_slot(slot: &str) -> (String, usize) {
    if let Some((base, n)) = slot.rsplit_once('_') {
        if let Ok(n) = n.parse::<usize>() {
            if (2..=MAX_KEYS).contains(&n) && base.ends_with("_KEY") {
                return (base.to_string(), n);
            }
        }
    }
    (slot.to_string(), 1)
}

pub fn slot_name(base: &str, n: usize) -> String {
    if n <= 1 { base.to_string() } else { format!("{base}_{n}") }
}

/// The catalogue in `providers.toml` without the hand-made `-k2`/`-k3` copies: the program makes
/// those itself from the keys the user has.
pub fn catalogue(providers: &Path) -> Result<Vec<ProviderConfig>> {
    let all = aiworld_core::llm::load_providers(providers)?;
    Ok(all.into_iter().filter(|p| split_slot(&p.api_key_env).1 == 1 && !p.name.ends_with("-k2") && !p.name.ends_with("-k3")).collect())
}

fn custom_slot(c: &Custom) -> String {
    let slug: String = c.name.chars().map(|ch| if ch.is_ascii_alphanumeric() { ch.to_ascii_uppercase() } else { '_' }).collect();
    format!("CUSTOM_{slug}_API_KEY")
}

fn custom_config(c: &Custom) -> ProviderConfig {
    ProviderConfig {
        name: c.name.clone(),
        base_url: c.base_url.clone(),
        model: c.model.clone(),
        api_key_env: custom_slot(c),
        rpm: c.rpm.max(1),
        rpd: 0,
        timeout_secs: 120,
        max_tokens: c.max_tokens.max(500),
        json_mode: true,
        output_cap: None,
        temperature: 0.8,
        max_attempts: 6,
        tpm: 0,
        extra: Default::default(),
        rate_group: None,
        allow_lookup: false,
        preferred_tasks: vec![],
        social_via_model: false,
        assess_via_model: true,
        paid: false,
        title: if c.title.is_empty() { None } else { Some(c.title.clone()) },
    }
}

/// Everything the program can offer: the catalogue plus the user's own models.
pub fn all_models(providers: &Path, s: &Settings) -> Result<Vec<ProviderConfig>> {
    let mut v = catalogue(providers)?;
    if valid_account(&s.cloudflare_account_id) {
        for model in v.iter_mut().filter(|m| m.api_key_env == "CLOUDFLARE_API_KEY") {
            model.base_url = model.base_url.replace("{account_id}", &s.cloudflare_account_id);
        }
    }
    v.extend(s.custom.iter().map(custom_config));
    Ok(v)
}

pub fn valid_account(id: &str) -> bool {
    id.len() == 32 && id.bytes().all(|b| b.is_ascii_hexdigit())
}

pub fn credits_allowed(s: &Settings, m: &ProviderConfig) -> bool {
    s.mistral_credits && m.name == "mistral-small-4" && m.api_key_env == "MISTRAL_API_KEY"
        && m.base_url == "https://api.mistral.ai/v1" && m.model == "mistral-small-latest"
}

/// A model is on when the user switched it on, or (no choice made yet) when it is free.
pub fn is_enabled(s: &Settings, m: &ProviderConfig) -> bool {
    match &s.enabled {
        Some(list) => list.contains(&m.name) && (!m.paid || s.paid_ok || credits_allowed(s, m)),
        None => !m.paid || credits_allowed(s, m),
    }
}

/// The minds a run will use: each switched-on model once for every key the user has for its
/// service. Interleave models so a large key list does not monopolise a small world.
pub fn effective(providers: &Path, s: &Settings) -> Result<Vec<ProviderConfig>> {
    let mut out = Vec::new();
    let models = all_models(providers, s)?;
    for n in 1..=MAX_KEYS {
        for m in models.iter().filter(|m| is_enabled(s, m)) {
            let slot = slot_name(&m.api_key_env, n);
            if s.key(&slot).is_empty() || m.base_url.contains("{account_id}") {
                continue;
            }
            let mut v = m.clone();
            v.allow_lookup = s.allow_lookup;
            v.preferred_tasks = s
                .routes
                .iter()
                .filter(|(_, name)| **name == m.name)
                .map(|(task, _)| task.clone())
                .collect();
            // Keep the configured limiter shared across slots of the same model.
            v.rate_group.get_or_insert_with(|| format!("model:{}", m.name));
            if n > 1 {
                v.name = format!("{}-k{n}", m.name);
                v.api_key_env = slot;
            }
            out.push(v);
        }
    }
    Ok(out)
}

/// Writes the providers file for this run and says which mind specification to use with it.
pub fn prepare(providers: &Path, s: &Settings, out_file: &Path) -> Result<String> {
    aiworld_core::llm::set_api_keys(s.keys.clone());
    if s.mode != "models" {
        return Ok("mock".into());
    }
    let minds = effective(providers, s)?;
    if minds.is_empty() {
        bail!("не выбрано ни одной модели с ключом. Добавьте ключ в «Настройки → Модели и ключи» или переключите режим на «Без моделей (демо)»");
    }
    aiworld_core::llm::save_providers(out_file, &minds)?;
    Ok(format!("mix:{}", minds.iter().map(|m| m.name.as_str()).collect::<Vec<_>>().join(",")))
}

fn mask(k: &str) -> Value {
    let k = k.trim();
    if k.is_empty() {
        return json!({"set": false});
    }
    let tail: String = k.chars().rev().take(4).collect::<Vec<_>>().into_iter().rev().collect();
    json!({"set": true, "tail": if k.chars().count() > 8 { tail } else { String::new() }, "len": k.chars().count()})
}

/// The settings page's data: services with their key slots (masked), models with their state.
pub fn describe(providers: &Path, s: &Settings) -> Result<Value> {
    let models = all_models(providers, s)?;
    let mut services: Vec<Value> = Vec::new();
    let mut seen: Vec<String> = Vec::new();
    for m in &models {
        if seen.contains(&m.api_key_env) {
            continue;
        }
        seen.push(m.api_key_env.clone());
        let is_custom = m.api_key_env.starts_with("CUSTOM_");
        let info = SERVICES.iter().find(|i| i.env == m.api_key_env);
        let keys: Vec<Value> = (1..=MAX_KEYS).map(|n| mask(s.key(&slot_name(&m.api_key_env, n)))).collect();
        let n_keys = keys.iter().filter(|k| k["set"] == true).count();
        let list: Vec<Value> = models
            .iter()
            .filter(|x| x.api_key_env == m.api_key_env)
            .map(|x| json!({"name": x.name, "model": x.model, "title": x.title, "paid": x.paid, "credits": credits_allowed(s, x), "enabled": is_enabled(s, x), "rpm": x.rpm}))
            .collect();
        services.push(json!({
            "env": m.api_key_env,
            "title": info.map(|i| i.title.to_string()).unwrap_or_else(|| m.title.clone().unwrap_or_else(|| m.name.clone())),
            "url": info.map(|i| i.url).unwrap_or(""),
            "note": info.map(|i| i.note).unwrap_or(""),
            "custom": is_custom,
            "keys": keys,
            "n_keys": n_keys,
            "models": list,
        }));
    }
    let custom: Vec<Value> = s.custom.iter().map(|c| json!(c)).collect();
    let n_minds = effective(providers, s).map(|v| v.len()).unwrap_or(0);
    Ok(json!({
        "mode": s.mode,
        "sandbase_ready": !s.sandbase_key.is_empty(),
        "paid_ok": s.paid_ok,
        "cloudflare_account_id": s.cloudflare_account_id,
        "parallel": s.parallel,
        "allow_lookup": s.allow_lookup,
        "routes": s.routes,
        "browser": s.browser,
        "idle_minutes": s.idle_minutes,
        "check_updates": s.check_updates,
        "max_keys": MAX_KEYS,
        "explicit_choice": s.enabled.is_some(),
        "services": services,
        "custom": custom,
        "n_minds": n_minds,
    }))
}

fn validate_key(value: &str) -> Result<()> {
    if value.len() > 400 || value.chars().any(|c| !c.is_ascii_graphic()) {
        bail!("Вставьте только ключ без пробелов, до 400 символов");
    }
    Ok(())
}

/// Match a pasted list against the current draft without saving or echoing secrets.
/// Indices refer to the original lines, including any blank rows.
pub fn preview_import(s: &Settings, base: &str, lines: &[Value]) -> Result<Value> {
    let mut seen = std::collections::HashSet::new();
    let mut free = Vec::new();
    for n in 1..=MAX_KEYS {
        let value = s.key(&slot_name(base, n));
        if value.is_empty() { free.push(n); } else { seen.insert(value); }
    }
    let mut rows = Vec::new();
    let mut duplicates = 0;
    for (i, line) in lines.iter().enumerate() {
        let value = line.as_str().context("Нужен список строк")?.trim();
        if value.is_empty() { continue; }
        validate_key(value).with_context(|| format!("Строка №{}", i + 1))?;
        if seen.insert(value) { rows.push(i); } else { duplicates += 1; }
    }
    if rows.len() > free.len() {
        bail!("Новых ключей — {}, свободных мест — {} из {MAX_KEYS}. Список не добавлен.", rows.len(), free.len());
    }
    let placements: Vec<_> = rows.into_iter().zip(free).collect();
    Ok(json!({"placements":placements,"duplicates":duplicates}))
}

/// Applies a change from the settings page. Fields that are absent stay as they are. `keys` maps a
/// slot to a new key, or to an empty string to delete it; a slot that is not mentioned is kept.
pub fn apply_patch(s: &mut Settings, patch: &Value) -> Result<()> {
    if let Some(keys) = patch.get("keys") {
        let mut next = s.keys.clone();
        let mut writer = s.sandbase_key.clone();
        let mut changed = std::collections::HashSet::new();
        for (slot, value) in keys.as_object().context("Нужен набор ключей")? {
            let (base, n) = split_slot(slot);
            if !base.ends_with("_KEY") || slot_name(&base, n) != *slot || slot.len() > 80
                || !slot.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') {
                bail!("Номер ключа должен быть от 1 до {MAX_KEYS}");
            }
            let value = value.as_str().context("Значение ключа должно быть строкой")?.trim();
            if base == crate::sandbase::SLOT {
                if n != 1 { bail!("Для SandBase нужен один ключ на сеанс"); }
                validate_key(value)?;
                writer = value.to_string();
            } else if value.is_empty() {
                next.remove(slot);
            } else {
                validate_key(value)?;
                changed.insert(base);
                next.insert(slot.clone(), value.to_string());
            }
        }
        for base in changed {
            let mut seen = HashMap::new();
            for n in 1..=MAX_KEYS {
                if let Some(value) = next.get(&slot_name(&base, n)) {
                    if let Some(prev) = seen.insert(value.trim(), n) {
                        bail!("Повтор ключа в полях №{prev} и №{n} ({base})");
                    }
                }
            }
        }
        // Replacing a direct Mistral credential must not transfer consent to another account.
        if s.mistral_credits && next.iter().any(|(slot, key)|
            split_slot(slot).0 == "MISTRAL_API_KEY" && s.keys.get(slot) != Some(key)) {
            s.mistral_credits = false;
        }
        s.keys = next;
        s.sandbase_key = writer;
    }
    if let Some(id) = patch.get("cloudflare_account_id") {
        let id = id.as_str().context("Нужен Account ID Cloudflare")?.trim();
        if !id.is_empty() && !valid_account(id) {
            bail!("Account ID Cloudflare должен содержать 32 шестнадцатеричных символа");
        }
        s.cloudflare_account_id = id.to_ascii_lowercase();
    }
    if !valid_account(&s.cloudflare_account_id) && s.keys.keys().any(|k| split_slot(k).0 == "CLOUDFLARE_API_KEY") {
        bail!("Укажите Account ID Cloudflare для токенов Workers AI");
    }
    if let Some(m) = patch.get("mode").and_then(Value::as_str) {
        if m != "mock" && m != "models" {
            bail!("режим: mock или models");
        }
        s.mode = m.into();
    }
    if let Some(e) = patch.get("enabled") {
        s.enabled = if e.is_null() { None } else { Some(serde_json::from_value(e.clone()).context("enabled: список имён моделей")?) };
    }
    if let Some(b) = patch.get("paid_ok").and_then(Value::as_bool) {
        s.paid_ok = b;
    }
    if let Some(v) = patch.get("allow_lookup").and_then(Value::as_bool) {
        s.allow_lookup = v;
    }
    if let Some(v) = patch.get("routes") {
        s.routes = serde_json::from_value(v.clone()).context("Неверные назначения моделей")?;
        s.routes.retain(|k, v| {
            !v.is_empty()
                && matches!(
                    k.as_str(),
                    "reflect" | "message" | "urgent" | "improvise" | "decompose" | "assess_business" | "social"
                )
        });
    }
    if let Some(n) = patch.get("parallel").and_then(Value::as_u64) {
        s.parallel = (n as usize).min(30);
    }
    if let Some(b) = patch.get("browser").and_then(Value::as_str) {
        if b != "app" && b != "browser" {
            bail!("browser: app или browser");
        }
        s.browser = b.into();
    }
    if let Some(n) = patch.get("idle_minutes").and_then(Value::as_u64) {
        s.idle_minutes = n.clamp(1, 24 * 60);
    }
    if let Some(b) = patch.get("check_updates").and_then(Value::as_bool) {
        s.check_updates = b;
    }
    if let Some(c) = patch.get("custom") {
        let list: Vec<Custom> = serde_json::from_value(c.clone()).context("custom: список моделей")?;
        for x in &list {
            if x.name.trim().is_empty() || !x.name.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '.') {
                bail!("имя своей модели: латиница, цифры, - _ .");
            }
            if !(x.base_url.starts_with("https://") || x.base_url.starts_with("http://")) || x.model.trim().is_empty() {
                bail!("своя модель «{}»: нужен адрес (https://…/v1) и имя модели", x.name);
            }
        }
        let mut names = std::collections::HashSet::new();
        if !list.iter().all(|x| names.insert(x.name.clone())) {
            bail!("имена своих моделей не должны повторяться");
        }
        s.custom = list;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn providers() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../providers.toml")
    }

    #[test]
    fn import_fills_gaps_and_ignores_duplicates_without_echoing_keys() {
        let mut s = Settings::default();
        let base = "GROQ_API_KEY";
        apply_patch(&mut s, &json!({"keys":{"GROQ_API_KEY_2":"example-2"}})).unwrap();
        let lines = json!(["", "example-1", "example-2", "example-1", " example-3 "]);
        let plan = preview_import(&s, base, lines.as_array().unwrap()).unwrap();
        assert_eq!(plan, json!({"placements":[[1,1],[4,3]],"duplicates":2}));
        assert_eq!(s.keys.len(), 1);
        let invalid = json!(["ok", "invalid pasted secret"]);
        let err = preview_import(&s, base, invalid.as_array().unwrap()).unwrap_err();
        assert!(!format!("{err:#}").contains("invalid pasted secret"));
        assert!(apply_patch(&mut s, &json!({"keys":{"GROQ_API_KEY_3":"example-2"}})).is_err());
        for slot in [
            "GROQ_API_KEY_51",
            "GROQ_API_KEY_02",
            "GROQ_API_KEY_0",
            "GROQ_API_KEY_1",
        ] {
            assert!(apply_patch(&mut s, &json!({"keys":{(slot):"x"}})).is_err());
        }
        assert_eq!(s.keys.len(), 1);
    }

    #[test]
    fn fifty_slots_are_routable_and_isolated_by_service() {
        let mut s = Settings::default();
        let base = "GROQ_API_KEY";
        let lines: Vec<_> = (1..=50)
            .map(|n| json!(format!("example-token-{n:03}")))
            .collect();
        let plan = preview_import(&s, base, &lines).unwrap();
        assert_eq!(plan["placements"][49], json!([49, 50]));
        let keys: HashMap<_, _> = lines
            .iter()
            .enumerate()
            .map(|(i, key)| (slot_name(base, i + 1), key))
            .collect();
        apply_patch(&mut s, &json!({"keys":keys})).unwrap();
        assert!(preview_import(&s, base, &[json!("extra")]).is_err());
        assert_eq!(
            preview_import(&s, "GOOGLE_API_KEY", &[json!("other")]).unwrap()["placements"][0],
            json!([0, 1])
        );
        assert_eq!(split_slot("GROQ_API_KEY_50"), (base.to_string(), 50));
        let masked = describe(&providers(), &s).unwrap();
        assert!(!masked.to_string().contains("example-token"));
        let service = masked["services"]
            .as_array()
            .unwrap()
            .iter()
            .find(|m| m["env"] == base)
            .unwrap();
        assert_eq!(service["n_keys"], 50);
        let minds = effective(&providers(), &s).unwrap();
        let last = minds
            .iter()
            .find(|m| m.name == "groq-gpt-oss-20b-k50")
            .unwrap();
        assert_eq!(last.api_key_env, "GROQ_API_KEY_50");
        assert_eq!(
            last.rate_group,
            minds
                .iter()
                .find(|m| m.name == "groq-gpt-oss-20b")
                .unwrap()
                .rate_group
        );
        assert!(last.rate_group.is_some());
        assert!(!minds[1].name.ends_with("-k2"));
    }

    #[test]
    fn sandbase_is_session_only_and_never_a_resident_or_fallback() {
        let mut s = Settings::default();
        let key = "synthetic-writer-key";
        assert_eq!(describe(&providers(), &s).unwrap()["sandbase_ready"], false);
        for bad in [json!({"SANDBASE_API_KEY_2":key}), json!({"SANDBASE_API_KEY":"two words"})] {
            assert!(apply_patch(&mut s, &json!({"keys":bad})).is_err());
            assert!(s.sandbase_key.is_empty());
        }
        apply_patch(&mut s, &json!({"keys":{"SANDBASE_API_KEY":key}, "mode":"models", "paid_ok":true})).unwrap();
        assert!(s.keys.is_empty());
        assert_eq!(s.sandbase_key, key);
        assert!(effective(&providers(), &s).unwrap().is_empty());
        let info = describe(&providers(), &s).unwrap();
        assert_eq!(info["sandbase_ready"], true);
        assert!(!info.to_string().contains(key));
        let disk = serde_json::to_string(&s).unwrap();
        assert!(!disk.contains(key));
        assert!(serde_json::from_str::<Settings>(&disk).unwrap().sandbase_key.is_empty());
        apply_patch(&mut s, &json!({"keys":{"SANDBASE_API_KEY":""}})).unwrap();
        assert!(s.sandbase_key.is_empty());
    }

    #[test]
    fn kitani_free_models_share_an_account_budget() {
        let mut s = Settings::default();
        apply_patch(&mut s, &json!({"keys":{"KITANI_API_KEY":"a","KITANI_API_KEY_50":"b"}})).unwrap();
        let models = effective(&providers(), &s).unwrap();
        assert_eq!(models.len(), 8);
        assert!(models.iter().all(|m| !m.paid && m.rate_group.as_deref() == Some("kitani")
            && m.base_url == "https://api.kitani.ai/v1" && m.rpm == 20 && m.rpd == 200
            && m.output_cap == Some(4096) && !m.json_mode));
    }

    #[test]
    fn slots_are_named_and_split_back() {
        assert_eq!(slot_name("GROQ_API_KEY", 1), "GROQ_API_KEY");
        assert_eq!(slot_name("GROQ_API_KEY", 3), "GROQ_API_KEY_3");
        assert_eq!(split_slot("GROQ_API_KEY_3"), ("GROQ_API_KEY".into(), 3));
        assert_eq!(split_slot("GROQ_API_KEY"), ("GROQ_API_KEY".into(), 1));
    }

    #[test]
    fn several_keys_make_several_minds_and_paid_models_stay_off() {
        let mut s = Settings::default();
        s.keys.insert("GROQ_API_KEY".into(), "a".into());
        s.keys.insert("GROQ_API_KEY_2".into(), "b".into());
        s.keys.insert("CROWLLM_API_KEY".into(), "c".into());
        s.routes.insert("message".into(), "groq-gpt-oss-20b".into());
        let minds = effective(&providers(), &s).unwrap();
        let groq: Vec<_> = minds
            .iter()
            .filter(|m| m.name.starts_with("groq-gpt-oss-20b"))
            .collect();
        assert!(groq.iter().all(|m| m.preferred_tasks == ["message"]));
        assert_eq!(groq.len(), 2, "one mind per key");
        assert_eq!(groq[1].name, "groq-gpt-oss-20b-k2");
        assert_eq!(groq[1].api_key_env, "GROQ_API_KEY_2");
        assert!(minds.iter().all(|m| !m.paid), "paid models are off by default");
        assert!(minds.iter().any(|m| m.name == "crow-laguna-free"));
        assert!(!minds.iter().any(|m| m.name.starts_with("coarena")), "no key, no mind");
        // The hand-made -k2/-k3 copies of the catalogue are not offered twice.
        assert!(minds.iter().filter(|m| m.name == "groq-gpt-oss-20b-k2").count() == 1);
        // A paid model works only when it is chosen and paid models are allowed.
        s.enabled = Some(vec!["crow-opus-5-5".into()]);
        assert!(effective(&providers(), &s).unwrap().is_empty());
        s.paid_ok = true;
        assert_eq!(effective(&providers(), &s).unwrap().len(), 1);
    }

    #[test]
    fn keys_are_masked_and_validated() {
        let mut s = Settings::default();
        apply_patch(&mut s, &json!({"keys": {"COHERE_API_KEY": "abcdefghijkl"}})).unwrap();
        let d = describe(&providers(), &s).unwrap();
        let text = d.to_string();
        assert!(!text.contains("abcdefghijkl") && text.contains("ijkl"), "only the tail is shown");
        assert!(apply_patch(&mut s, &json!({"keys": {"COHERE_API_KEY": "has space"}})).is_err());
        assert!(apply_patch(&mut s, &json!({"keys": {"PATH": "x"}})).is_err(), "only key slots can be set");
        apply_patch(&mut s, &json!({"keys": {"COHERE_API_KEY": ""}})).unwrap();
        assert!(s.keys.is_empty(), "an empty value deletes the key");
    }

    #[test]
    fn models_mode_without_a_key_refuses_to_start() {
        let mut s = Settings::default();
        s.mode = "models".into();
        let f = std::env::temp_dir().join("aiworld-test-providers.toml");
        assert!(prepare(&providers(), &s, &f).is_err());
        s.mode = "mock".into();
        assert_eq!(prepare(&providers(), &s, &f).unwrap(), "mock");
    }
}
