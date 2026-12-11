//! "Is there a newer version?": one request to GitHub's public releases API. The program never
//! downloads or installs anything by itself; it shows a button that opens the download page, and
//! the new installer replaces the old version in place.

use crate::app::*;
use serde_json::{Value, json};

const CACHE_SECS: u64 = 6 * 3600;

fn parse_ver(v: &str) -> Option<Vec<u64>> {
    let v = v.trim().trim_start_matches(['v', 'V']);
    let nums: Vec<u64> = v.split('.').map(|p| p.split(|c: char| !c.is_ascii_digit()).next().unwrap_or("").parse().ok()).collect::<Option<Vec<_>>>()?;
    if nums.is_empty() { None } else { Some(nums) }
}

pub fn is_newer(latest: &str, current: &str) -> bool {
    match (parse_ver(latest), parse_ver(current)) {
        (Some(a), Some(b)) => a > b,
        _ => false,
    }
}

fn wanted_asset(name: &str) -> bool {
    let n = name.to_lowercase();
    match std::env::consts::OS {
        "windows" => n.ends_with("setup.exe"),
        "macos" => n.contains("macos") && n.ends_with(".zip"),
        _ => n.contains("linux") && (n.ends_with(".tar.gz") || n.ends_with(".zip")),
    }
}

pub fn fetch() -> Result<Value, String> {
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .tls_config(ureq::tls::TlsConfig::builder().root_certs(ureq::tls::RootCerts::PlatformVerifier).build())
        .timeout_global(Some(std::time::Duration::from_secs(12)))
        .http_status_as_error(false)
        .build()
        .into();
    let url = format!("https://api.github.com/repos/{REPO}/releases/latest");
    let mut resp = agent.get(&url).header("Accept", "application/vnd.github+json").header("User-Agent", "AIWorld-app").call().map_err(|e| format!("нет связи с GitHub: {e}"))?;
    let status = resp.status().as_u16();
    let text = resp.body_mut().read_to_string().map_err(|e| format!("ответ GitHub не прочитан: {e}"))?;
    if status == 404 {
        return Ok(json!({"none": true}));
    }
    if status != 200 {
        return Err(format!("GitHub ответил {status}"));
    }
    serde_json::from_str(&text).map_err(|e| format!("ответ GitHub не разобран: {e}"))
}

/// The cached answer, or a fresh one when it is older than six hours (or `force`).
pub fn check(app: &App, force: bool) -> Value {
    let cur = version();
    {
        let c = app.update.lock().unwrap();
        if let Some((at, v)) = c.as_ref() {
            if !force && now_unix() - *at < CACHE_SECS {
                return v.clone();
            }
        }
    }
    let out = match fetch() {
        Ok(rel) if rel.get("none").is_some() => json!({"current": cur, "ok": true, "newer": false, "note": "Релизов пока нет."}),
        Ok(rel) => {
            let tag = rel["tag_name"].as_str().unwrap_or("").to_string();
            let download = rel["assets"].as_array().and_then(|a| a.iter().find(|x| x["name"].as_str().is_some_and(wanted_asset))).and_then(|x| x["browser_download_url"].as_str()).unwrap_or("").to_string();
            let notes: String = rel["body"].as_str().unwrap_or("").chars().take(2500).collect();
            json!({
                "ok": true,
                "current": cur,
                "latest": tag.trim_start_matches('v'),
                "newer": is_newer(&tag, &cur),
                "page": rel["html_url"],
                "download": download,
                "notes": notes,
                "published": rel["published_at"],
                "dev_build": parse_ver(&cur).is_none(),
                "checked": stamp(now_unix()),
            })
        }
        Err(e) => json!({"ok": false, "current": cur, "error": e}),
    };
    if out["ok"] == true {
        *app.update.lock().unwrap() = Some((now_unix(), out.clone()));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn versions_compare_by_number() {
        assert!(is_newer("v0.2.10", "0.2.9"));
        assert!(!is_newer("v0.2.9", "0.2.9"));
        assert!(!is_newer("v0.2.8", "0.2.9"));
        assert!(is_newer("0.3.0", "0.2.99"));
        assert!(!is_newer("garbage", "0.2.9"));
    }
}
