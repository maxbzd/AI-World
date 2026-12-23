// The Windows build is a window program: no black console behind it.
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]
//! AI World, the desktop program: one file to start. It runs a small web server on this computer
//! only (127.0.0.1), shows the game's menu and the city in its own window, keeps the user's worlds
//! and settings in the user's data folder, and exports everything that happened on request.

mod api;
mod studio;
mod studio_model;
mod compare;
mod app;
mod export;
mod sandbase;
mod dictation;
mod settings;
mod session_import;
mod update;
mod worlds;

use app::*;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::AtomicBool;
use std::time::Duration;

mod windows188;
const PREVIEW: bool = windows188::ENABLED || match option_env!("AIWORLD_PREVIEW") {
    Some(v) => matches!(v.as_bytes(), [b'1']),
    None => false,
};
const PORTS: std::ops::RangeInclusive<u16> = if PREVIEW { 8877..=8887 } else { 8787..=8797 };

pub fn open_path(path: &str) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = std::process::Command::new("explorer").arg(path).creation_flags(0x0800_0000).spawn();
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("open").arg(path).spawn();
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        let _ = std::process::Command::new("xdg-open").arg(path).spawn();
    }
}

/// Opens the program's window: Edge or Chrome as an "app" window (no tabs, no address bar), or the
/// default browser when neither is there or the user prefers it.
fn open_ui(url: &str, mode: &str) {
    if std::env::var("AIWORLD_NO_BROWSER").is_ok() {
        return;
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        if mode == "app" {
            let pf = std::env::var("ProgramFiles").unwrap_or_else(|_| r"C:\Program Files".into());
            let pf86 = std::env::var("ProgramFiles(x86)").unwrap_or_else(|_| r"C:\Program Files (x86)".into());
            let local = std::env::var("LOCALAPPDATA").unwrap_or_default();
            let cands = [
                format!(r"{pf86}\Microsoft\Edge\Application\msedge.exe"),
                format!(r"{pf}\Microsoft\Edge\Application\msedge.exe"),
                format!(r"{pf}\Google\Chrome\Application\chrome.exe"),
                format!(r"{pf86}\Google\Chrome\Application\chrome.exe"),
                format!(r"{local}\Google\Chrome\Application\chrome.exe"),
            ];
            for c in cands {
                if std::path::Path::new(&c).exists() {
                    if std::process::Command::new(&c).arg(format!("--app={url}")).arg("--window-size=1480,940").creation_flags(0x0800_0000).spawn().is_ok() {
                        return;
                    }
                }
            }
        }
        let _ = std::process::Command::new("cmd").args(["/C", "start", "", url]).creation_flags(0x0800_0000).spawn();
    }
    #[cfg(target_os = "macos")]
    {
        let _ = mode;
        let _ = std::process::Command::new("open").arg(url).spawn();
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        let _ = mode;
        let _ = std::process::Command::new("xdg-open").arg(url).spawn();
    }
}

/// The folder with the program's files (providers.toml, data/, viewer/, menu/).
fn find_root() -> Option<PathBuf> {
    if windows188::ENABLED {
        let dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
        return worlds::pack_ok(&dir).then_some(dir);
    }
    let mut cands: Vec<PathBuf> = Vec::new();
    if let Ok(p) = std::env::var("AIWORLD_HOME") {
        cands.push(p.into());
    }
    if let Ok(exe) = std::env::current_exe() {
        let mut d = exe.parent().map(|p| p.to_path_buf());
        for _ in 0..5 {
            if let Some(x) = d {
                cands.push(x.clone());
                d = x.parent().map(|p| p.to_path_buf());
            } else {
                break;
            }
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        cands.push(cwd);
    }
    cands.into_iter().find(|c| worlds::pack_ok(c))
}

fn data_dir(root: &std::path::Path, arg: Option<String>) -> (PathBuf, bool) {
    if let Some(d) = arg.or_else(|| (!windows188::ENABLED).then(|| std::env::var("AIWORLD_DATA").ok()).flatten()) {
        return (d.into(), false);
    }
    if root.join("portable.flag").exists() {
        return (root.join(if windows188::ENABLED { windows188::PORTABLE } else { "UserData" }), true);
    }
    #[cfg(windows)]
    let base = std::env::var("APPDATA").map(PathBuf::from).unwrap_or_else(|_| PathBuf::from("."));
    #[cfg(target_os = "macos")]
    let base = std::env::var("HOME").map(|h| PathBuf::from(h).join("Library/Application Support")).unwrap_or_else(|_| PathBuf::from("."));
    #[cfg(all(unix, not(target_os = "macos")))]
    let base = std::env::var("XDG_DATA_HOME").map(PathBuf::from).or_else(|_| std::env::var("HOME").map(|h| PathBuf::from(h).join(".local/share"))).unwrap_or_else(|_| PathBuf::from("."));
    #[cfg(windows)]
    let name = if windows188::ENABLED { windows188::PRODUCT } else if PREVIEW { "AI World Preview" } else { "AI World" };
    #[cfg(not(windows))]
    let name = if windows188::ENABLED { windows188::PRODUCT } else if PREVIEW { "ai-world-preview" } else { "ai-world" };
    (base.join(name), false)
}

/// Is one of our own copies already listening on this port?
fn is_ours(port: u16) -> bool {
    let addr: SocketAddr = ([127, 0, 0, 1], port).into();
    let Ok(mut s) = TcpStream::connect_timeout(&addr, Duration::from_millis(300)) else { return false };
    let _ = s.set_read_timeout(Some(Duration::from_millis(1500)));
    let _ = s.set_write_timeout(Some(Duration::from_millis(1500)));
    if s.write_all(format!("GET /app/api/ping HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n").as_bytes()).is_err() {
        return false;
    }
    let mut buf = String::new();
    let _ = s.read_to_string(&mut buf);
    buf.contains("\"app\":\"aiworld\"")
}

fn fatal(data: &std::path::Path, msg: &str) -> ! {
    let _ = std::fs::create_dir_all(data);
    let f = data.join("error.txt");
    let _ = std::fs::write(&f, format!("AI World не запустился.\n\n{msg}\n\nПопробуйте переустановить программу или напишите об этом разработчику, приложив этот файл.\n"));
    open_path(&f.display().to_string());
    eprintln!("{msg}");
    std::process::exit(1);
}

fn main() {
    let mut session_settings = false;
    let mut import_origin = None;
    let mut args = std::env::args().skip(1);
    let (mut port_arg, mut data_arg, mut no_browser) = (None::<u16>, None::<String>, false);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--version" | "-V" => {
                println!("AI World {}", version());
                return;
            }
            "--port" => port_arg = args.next().and_then(|v| v.parse().ok()),
            "--data" => data_arg = args.next(),
            "--no-browser" => no_browser = true,
            "--session-settings" => session_settings = true,
            "--session-import" => import_origin = Some(args.next().unwrap_or_default()),
            "--help" | "-h" => {
                println!("AI World {}\n\nПараметры:\n  --port N        порт на 127.0.0.1 (по умолчанию 8787..8797)\n  --data ПАПКА    где хранить миры и настройки\n  --no-browser    не открывать окно\n  --session-settings    не читать и не записывать файл настроек\n  --session-import URL    разовый импорт через личный HTTPS-просмотр Codex вместе с --session-settings\n  --version       показать версию", version());
                return;
            }
            _ => {}
        }
    }
    if windows188::ENABLED && (port_arg.is_some() || data_arg.is_some() || import_origin.is_some()) {
        eprintln!("Lab 188 has a reserved port and profile.");
        std::process::exit(2);
    }
    let preview = import_origin.map(|url| {
        session_import::Preview::parse(&url, session_settings).unwrap_or_else(|| {
            eprintln!("Нужны --session-settings и адрес личного HTTPS-просмотра Codex.");
            std::process::exit(2);
        })
    });
    if no_browser {
        unsafe { std::env::set_var("AIWORLD_NO_BROWSER", "1") };
    }
    let Some(root) = find_root() else {
        fatal(&std::env::temp_dir().join(if windows188::ENABLED { windows188::PRODUCT } else { "AI World" }), "Не найдены файлы программы (providers.toml и папка data). Запускайте AIWorld рядом с ними, не переносите один только exe-файл.");
    };
    let (data, portable) = data_dir(&root, data_arg);
    let _ = std::fs::create_dir_all(&data);

    // One copy at a time: a second start just brings the first one's window up.
    let ports: Vec<u16> = match port_arg {
        Some(p) => vec![p],
        None if windows188::ENABLED => vec![windows188::port(portable)],
        None => PORTS.collect(),
    };
    let mut settings = if session_settings {
        let mut settings = settings::Settings { mode: "models".into(), check_updates: false, ..Default::default() };
        if preview.is_some() {
            // The import page does not send the desktop window's heartbeat.
            settings.idle_minutes = 120;
        }
        settings
    } else {
        settings::Settings::load(&data.join("settings.json"))
    };
    if PREVIEW { settings.check_updates = false; }
    for p in &ports {
        if !windows188::ENABLED && !session_settings && is_ours(*p) {
            open_ui(&format!("http://127.0.0.1:{p}/menu/"), &settings.browser);
            return;
        }
    }
    let rt = tokio::runtime::Builder::new_multi_thread().enable_all().build().unwrap_or_else(|e| fatal(&data, &format!("{e}")));
    let listener = rt.block_on(async {
        for p in &ports {
            if let Ok(l) = tokio::net::TcpListener::bind(("127.0.0.1", *p)).await {
                return Some(l);
            }
        }
        None
    });
    let Some(listener) = listener else {
        fatal(&data, &format!("Не удалось занять ни один порт из {}..{} на этом компьютере (их держит другая программа).", ports[0], ports[ports.len() - 1]));
    };
    let port = listener.local_addr().map(|a| a.port()).unwrap_or(8787);

    let app = Arc::new(App {
        data: data.clone(),
        root: root.clone(),
        port,
        portable,
        session_settings,
        settings: std::sync::RwLock::new(settings.clone()),
        current: std::sync::RwLock::new(None),
        last_seen: std::sync::atomic::AtomicU64::new(now_unix()),
        quit: AtomicBool::new(false),
        job: std::sync::Mutex::new(None),
        update: std::sync::Mutex::new(None),
        switch: tokio::sync::Mutex::new(()),
    });
    {
        let app = app.clone();
        std::panic::set_hook(Box::new(move |info| app.log(&format!("PANIC: {info}"))));
    }
    app.log(&format!("start {} on port {port}, data {}, root {}, portable {portable}", version(), data.display(), root.display()));
    aiworld_core::llm::set_api_keys(settings.keys.clone());

    let url = format!("http://127.0.0.1:{port}/menu/");
    let router = api::router(app.clone());
    rt.block_on(async move {
        if let Some(preview) = preview {
            let import_listener = tokio::net::TcpListener::bind(("0.0.0.0", preview.port)).await
                .unwrap_or_else(|e| fatal(&data, &format!("Не удалось открыть порт импорта: {e}")));
            let imports = preview.router(app.clone());
            tokio::spawn(async move {
                if let Err(e) = axum::serve(import_listener, imports).await {
                    eprintln!("Импорт остановлен: {e}");
                }
            });
        }
        // Closes itself when its window is gone for a while and nothing is being computed.
        let a = app.clone();
        tokio::spawn(async move {
            loop {
                tokio::time::sleep(Duration::from_secs(20)).await;
                let idle = now_unix().saturating_sub(a.last_seen.load(std::sync::atomic::Ordering::Relaxed));
                let limit = a.settings.read().unwrap().idle_minutes * 60;
                let busy = a.is_running() || a.job.lock().unwrap().as_ref().is_some_and(|j| !j.finished);
                if idle > limit && !busy {
                    a.log("no window for a while: exiting");
                    a.close_world();
                    std::process::exit(0);
                }
            }
        });
        let opener = settings.browser.clone();
        tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(250)).await;
            open_ui(&url, &opener);
        });
        if let Err(e) = axum::serve(listener, router).await {
            fatal(&data, &format!("Сервер остановился: {e}"));
        }
    });
}
