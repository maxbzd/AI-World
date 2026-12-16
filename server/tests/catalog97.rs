//! Real R6 HTTP router, synthetic save, no external traffic.
use aiworld_core::{
    catalog::{Mode, Start},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
};
use aiworld_server::{Config, build_app_with_world_id};
use serde_json::Value;
use std::path::PathBuf;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
};

async fn get(port: u16, path: &str, code: u16) -> String {
    let mut sock = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
    let req = format!(
        "GET /api/internet/catalog?{path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
    );
    sock.write_all(req.as_bytes()).await.unwrap();
    let mut raw = String::new();
    sock.read_to_string(&mut raw).await.unwrap();
    assert!(raw.starts_with(&format!("HTTP/1.1 {code} ")), "{raw}");
    if code == 200 {
        assert!(raw.to_lowercase().contains("cache-control: no-store"));
    }
    raw.split_once("\r\n\r\n").unwrap().1.into()
}

#[tokio::test]
async fn scoped_http_reopens_without_disclosing_or_creating_an_app() {
    let tmp = tempfile::tempdir().unwrap();
    let pack = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let db = tmp.path().join("a.db");
    let sim = Start {
        catalog: Mode::Empty,
        founder: Some(1),
        first_app: Some("Private draft".into()),
    }
    .create(
        &db,
        Pack::load(&pack).unwrap(),
        97012,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    let counts = sim.store.event_counts().unwrap();
    drop(sim);
    let cfg = Config {
        db,
        pack,
        static_dir: None,
    };
    for id in ["one", "copy"] {
        let (app, _) = build_app_with_world_id(&cfg, Some(id.into())).unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        let handle = tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
        let path = format!("world_id={id}&lang=uk&query=Twitter");
        let raw = get(port, &path, 200).await;
        let shelf: Value = serde_json::from_str(&raw).unwrap();
        assert_eq!(shelf["world_id"], id);
        assert_eq!(shelf["revision"], 14);
        assert_eq!(shelf["mode"], "empty");
        assert_eq!(shelf["simulation"], true);
        assert_eq!(shelf["language"], "uk");
        assert_eq!(shelf["apps"], serde_json::json!([]));
        for key in [
            "Private draft",
            "account_id",
            "developer_only",
            "Twitter",
            "seed",
        ] {
            assert!(!raw.contains(key), "{raw}");
        }
        assert_eq!(get(port, &path, 200).await, raw);
        get(
            port,
            if id == "copy" {
                "world_id=one"
            } else {
                "world_id=copy"
            },
            409,
        )
        .await;
        for bad in ["", "&checked=quote_origin", "&query=other", "&lang=ru"] {
            let invalid = if bad.is_empty() {
                "query=x".into()
            } else {
                format!("{path}{bad}")
            };
            get(port, &invalid, 400).await;
        }
        handle.abort();
        let store = aiworld_core::store::Store::open(&cfg.db).unwrap();
        assert_eq!(counts, store.event_counts().unwrap());
    }
}
