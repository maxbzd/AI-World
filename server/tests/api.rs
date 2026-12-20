use aiworld_core::mind::{Brain, CacheMode};
use aiworld_core::mock::MockMind;
use aiworld_core::pack::Pack;
use aiworld_core::sim::Sim;
use aiworld_server::{Config, serve};
use futures_util::{SinkExt, StreamExt};
use serde_json::{Value, json};
use std::path::PathBuf;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;

struct TestServer {
    port: u16,
    _dir: tempfile::TempDir,
    _static: tempfile::TempDir,
}

fn pack_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")
}

async fn start() -> TestServer {
    let dir = tempfile::tempdir().unwrap();
    let st = tempfile::tempdir().unwrap();
    std::fs::write(st.path().join("index.html"), "<h1>hi</h1>").unwrap();
    std::fs::write(st.path().join("app.js"), "console.log(1)").unwrap();
    let db = dir.path().join("world.db");
    {
        let sim = Sim::create(&db, Pack::load(&pack_dir()).unwrap(), 7, 12, Brain::new(Box::new(MockMind), CacheMode::Record)).unwrap();
        drop(sim);
    }
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let cfg = Config { db, pack: pack_dir(), static_dir: Some(st.path().to_path_buf()) };
    tokio::spawn(async move { serve(cfg, listener).await.unwrap() });
    TestServer { port, _dir: dir, _static: st }
}

struct Resp {
    status: u16,
    headers: String,
    body: Vec<u8>,
}

impl Resp {
    fn json(&self) -> Value {
        serde_json::from_slice(&self.body).unwrap_or_else(|e| panic!("not json ({e}): {}", String::from_utf8_lossy(&self.body)))
    }
    fn header(&self, name: &str) -> Option<String> {
        self.headers.lines().find_map(|l| {
            let (k, v) = l.split_once(':')?;
            k.eq_ignore_ascii_case(name).then(|| v.trim().to_string())
        })
    }
}

async fn http(port: u16, method: &str, path: &str, body: Option<&str>, extra: &[(&str, &str)]) -> Resp {
    let mut s = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
    let mut req = format!("{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n");
    for (k, v) in extra {
        req += &format!("{k}: {v}\r\n");
    }
    if let Some(b) = body {
        req += &format!("Content-Type: application/json\r\nContent-Length: {}\r\n", b.len());
    }
    req += "\r\n";
    if let Some(b) = body {
        req += b;
    }
    s.write_all(req.as_bytes()).await.unwrap();
    let mut raw = Vec::new();
    s.read_to_end(&mut raw).await.unwrap();
    let split = raw.windows(4).position(|w| w == b"\r\n\r\n").expect("no header end");
    let head = String::from_utf8_lossy(&raw[..split]).to_string();
    let mut body = raw[split + 4..].to_vec();
    if head.to_ascii_lowercase().contains("transfer-encoding: chunked") {
        body = dechunk(&body);
    }
    let status = head.split_whitespace().nth(1).unwrap().parse().unwrap();
    Resp { status, headers: head, body }
}

fn dechunk(mut b: &[u8]) -> Vec<u8> {
    let mut out = Vec::new();
    loop {
        let nl = b.windows(2).position(|w| w == b"\r\n").unwrap();
        let n = usize::from_str_radix(std::str::from_utf8(&b[..nl]).unwrap().trim(), 16).unwrap();
        if n == 0 {
            return out;
        }
        out.extend_from_slice(&b[nl + 2..nl + 2 + n]);
        b = &b[nl + 2 + n + 2..];
    }
}

async fn ws_next(ws: &mut (impl StreamExt<Item = Result<Message, tokio_tungstenite::tungstenite::Error>> + Unpin)) -> Value {
    loop {
        let m = tokio::time::timeout(std::time::Duration::from_secs(60), ws.next()).await.expect("ws timeout").expect("ws closed").unwrap();
        if let Message::Text(t) = m {
            return serde_json::from_str(t.as_str()).unwrap();
        }
    }
}

#[tokio::test]
async fn world_snapshot_shape() {
    let s = start().await;
    let r = http(s.port, "GET", "/api/world", None, &[]).await;
    assert_eq!(r.status, 200);
    let w = r.json();
    assert_eq!(w["seed"], 7);
    assert_eq!(w["date"], "2019-01-01");
    assert_eq!(w["digest"].as_str().unwrap().len(), 16);
    assert!(!w["districts"].as_array().unwrap().is_empty());
    assert!(w["districts"][0]["name"].is_string());
    let res = w["residents"].as_array().unwrap();
    assert_eq!(res.len(), 12);
    let r0 = &res[0];
    for k in ["id", "name", "sex", "age", "alive", "district", "profession", "cash_uah", "wage_uah", "lifestyle", "body", "traits", "skill", "relations", "diary"] {
        assert!(r0.get(k).is_some(), "missing {k}");
    }
    assert!(["female", "male"].contains(&r0["sex"].as_str().unwrap()));
    assert!(["budget", "standard", "premium"].contains(&r0["lifestyle"].as_str().unwrap()));
    for k in ["health", "energy", "fitness", "appearance", "mood"] {
        assert!(r0["body"][k].is_number());
    }
    for k in ["openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"] {
        assert!(r0["traits"][k].is_number());
    }
}

#[tokio::test]
async fn events_paging_and_validation() {
    let s = start().await;
    let r = http(s.port, "GET", "/api/events?limit=5", None, &[]).await;
    assert_eq!(r.status, 200);
    let j = r.json();
    let evs = j["events"].as_array().unwrap();
    assert_eq!(evs.len(), 5);
    assert_eq!(evs[0]["kind"], "world_created");
    assert!(evs[0]["subject"].is_null());
    assert_eq!(evs[0]["date"], "2019-01-01 00:00");
    assert_eq!(evs[1]["kind"], "born");
    assert!(evs[1]["subject"].is_number());
    assert_eq!(evs[1]["payload"]["type"], "born");
    let last = j["last_seq"].as_i64().unwrap();
    assert_eq!(last, evs[4]["seq"]);
    let r2 = http(s.port, "GET", &format!("/api/events?after={last}&limit=100"), None, &[]).await.json();
    assert_eq!(r2["events"].as_array().unwrap().len(), 8); // 1 world_created + 12 born = 13 in total
    assert!(r2["events"][0]["seq"].as_i64().unwrap() > last);
    assert_eq!(http(s.port, "GET", "/api/events?limit=0", None, &[]).await.status, 400);
    assert_eq!(http(s.port, "GET", "/api/events?limit=5001", None, &[]).await.status, 400);
    let r = http(s.port, "GET", "/api/events?limit=abc", None, &[]).await;
    assert!(r.status == 400);
}

#[tokio::test]
async fn run_endpoint_and_errors() {
    let s = start().await;
    let r = http(s.port, "POST", "/api/run", Some(r#"{"days":60}"#), &[]).await;
    assert_eq!(r.status, 200, "{}", String::from_utf8_lossy(&r.body));
    let j = r.json();
    assert_eq!(j["from"], "2019-01-01");
    assert_eq!(j["to"], "2019-03-02");
    for k in ["reflections", "actions_ok", "actions_refused", "deaths", "distress", "events"] {
        assert!(j["stats"][k].is_number(), "{k}");
    }
    assert!(j["stats"]["events"].as_u64().unwrap() > 0);
    let w = http(s.port, "GET", "/api/world", None, &[]).await.json();
    assert_eq!(w["date"], "2019-03-02");

    let j = http(s.port, "POST", "/api/run", Some(r#"{"months":1}"#), &[]).await.json();
    assert_eq!(j["to"], "2019-04-02");
    let j = http(s.port, "POST", "/api/run", Some(r#"{"until":"2019-06-01"}"#), &[]).await.json();
    assert_eq!(j["to"], "2019-06-01");

    // events produced by runs are visible
    let ev = http(s.port, "GET", "/api/events?after=13&limit=5000", None, &[]).await.json();
    assert!(ev["events"].as_array().unwrap().iter().any(|e| e["kind"] == "reflected"));

    for bad in [r#"{}"#, r#"{"days":1,"months":1}"#, r#"{"until":"nonsense"}"#, r#"{"until":"2019-01-01"}"#, r#"{"days":-3}"#, r#"not json"#] {
        let r = http(s.port, "POST", "/api/run", Some(bad), &[]).await;
        assert_eq!(r.status, 400, "{bad}");
        assert!(r.json()["error"].is_string());
    }
    assert_eq!(http(s.port, "GET", "/api/nope", None, &[]).await.status, 404);
    assert!(http(s.port, "GET", "/api/nope", None, &[]).await.json()["error"].is_string());
}

#[tokio::test]
async fn concurrent_run_gets_409() {
    let s = start().await;
    let port = s.port;
    let long = tokio::spawn(async move { http(port, "POST", "/api/run", Some(r#"{"months":600}"#), &[]).await });
    let mut got_409 = false;
    for _ in 0..200 {
        tokio::time::sleep(std::time::Duration::from_millis(20)).await;
        let r = http(port, "POST", "/api/run", Some(r#"{"days":1}"#), &[]).await;
        if r.status == 409 {
            assert!(r.json()["error"].is_string());
            got_409 = true;
            break;
        }
        if long.is_finished() {
            break;
        }
    }
    assert!(got_409, "expected a 409 while the long run is in progress");
    assert_eq!(long.await.unwrap().status, 200);
}

#[tokio::test]
async fn websocket_flow() {
    let s = start().await;
    let (mut ws, _) = tokio_tungstenite::connect_async(format!("ws://127.0.0.1:{}/ws", s.port)).await.unwrap();
    let hello = ws_next(&mut ws).await;
    assert_eq!(hello["type"], "hello");
    let start_seq = hello["last_seq"].as_i64().unwrap();
    assert_eq!(start_seq, 13);

    ws.send(Message::Text(json!({"type": "run", "days": 120}).to_string().into())).await.unwrap();
    assert_eq!(ws_next(&mut ws).await["type"], "run_started");
    let mut seen = 0usize;
    let mut last = start_seq;
    let mut got_state = false;
    loop {
        let m = ws_next(&mut ws).await;
        match m["type"].as_str().unwrap() {
            "events" => {
                let evs = m["events"].as_array().unwrap();
                assert!(!evs.is_empty() && evs.len() <= 500);
                assert!(evs[0]["seq"].as_i64().unwrap() == last + 1, "contiguous seq");
                last = m["last_seq"].as_i64().unwrap();
                assert_eq!(last, evs.last().unwrap()["seq"]);
                seen += evs.len();
                assert!(!got_state);
            }
            "state" => {
                got_state = true;
                assert_eq!(m["world"]["residents"].as_array().unwrap().len(), 12);
                assert_eq!(m["world"]["date"], "2019-05-01");
            }
            "run_finished" => {
                assert_eq!(m["stats"]["events"].as_u64().unwrap() as usize, seen);
                break;
            }
            other => panic!("unexpected {other}"),
        }
    }
    assert!(got_state && seen > 0);

    // A second client sees runs started over HTTP too.
    let (mut ws2, _) = tokio_tungstenite::connect_async(format!("ws://127.0.0.1:{}/ws", s.port)).await.unwrap();
    assert_eq!(ws_next(&mut ws2).await["last_seq"], last);
    let port = s.port;
    tokio::spawn(async move { http(port, "POST", "/api/run", Some(r#"{"days":30}"#), &[]).await });
    assert_eq!(ws_next(&mut ws2).await["type"], "run_started");

    // bad client message gets an error reply
    ws2.send(Message::Text("{\"type\":\"bogus\"}".into())).await.unwrap();
    loop {
        let m = ws_next(&mut ws2).await;
        if m["type"] == "error" {
            break;
        }
        assert!(["events", "state", "run_finished"].contains(&m["type"].as_str().unwrap()));
    }
}

#[tokio::test]
async fn static_files_and_cors() {
    let s = start().await;
    let r = http(s.port, "GET", "/", None, &[]).await;
    assert_eq!(r.status, 200);
    assert!(r.header("content-type").unwrap().starts_with("text/html"));
    assert_eq!(String::from_utf8_lossy(&r.body), "<h1>hi</h1>");
    let r = http(s.port, "GET", "/app.js", None, &[]).await;
    assert!(r.header("content-type").unwrap().contains("javascript"));
    assert_eq!(http(s.port, "GET", "/missing.txt", None, &[]).await.status, 404);

    let r = http(s.port, "GET", "/api/world", None, &[("Origin", "http://localhost:5173")]).await;
    assert_eq!(r.header("access-control-allow-origin").as_deref(), Some("http://localhost:5173"));
    let r = http(s.port, "GET", "/api/world", None, &[("Origin", "http://127.0.0.1:9")]).await;
    assert_eq!(r.header("access-control-allow-origin").as_deref(), Some("http://127.0.0.1:9"));
    let r = http(s.port, "GET", "/api/world", None, &[("Origin", "http://evil.example")]).await;
    assert!(r.header("access-control-allow-origin").is_none());
    let r = http(s.port, "GET", "/api/world", None, &[("Origin", "http://localhost.evil.example")]).await;
    assert!(r.header("access-control-allow-origin").is_none());

    // websocket from a foreign origin is refused
    let mut req = format!("ws://127.0.0.1:{}/ws", s.port).into_client_request().unwrap();
    req.headers_mut().insert("Origin", "http://evil.example".parse().unwrap());
    assert!(tokio_tungstenite::connect_async(req).await.is_err());
}

#[tokio::test]
async fn rankings_dossier_and_god_endpoints() {
    let s = start().await;
    let r = http(s.port, "GET", "/api/rankings?limit=3", None, &[]).await;
    assert_eq!(r.status, 200);
    let j = r.json();
    assert!(j["residents"].as_array().unwrap().len() >= 25);
    assert!(j["residents"][0]["rows"].as_array().unwrap().len() <= 3);
    let st = http(s.port, "GET", "/api/stats", None, &[]).await.json();
    assert_eq!(st["population"]["alive"], 12);

    let d = http(s.port, "GET", "/api/resident/1", None, &[]).await;
    assert_eq!(d.status, 200);
    let d = d.json();
    for k in ["biography", "finance", "body", "traits", "legal", "social", "timeline", "relations", "businesses", "languages"] {
        assert!(d.get(k).is_some(), "missing {k}");
    }
    assert_eq!(http(s.port, "GET", "/api/resident/999", None, &[]).await.status, 404);

    let body = r#"{"targets":[1],"ops":[{"op":"set_cash","uah":7777000},{"op":"rename","name":"Тест Тестович"}],"note":"проверка"}"#;
    let g = http(s.port, "POST", "/api/god", Some(body), &[("Content-Type", "application/json")]).await;
    assert_eq!(g.status, 200, "{}", String::from_utf8_lossy(&g.body));
    let d = http(s.port, "GET", "/api/resident/1", None, &[]).await.json();
    assert_eq!(d["name"], "Тест Тестович");
    assert_eq!(d["finance"]["cash_uah"], 7777000.0);
    let top = http(s.port, "GET", "/api/rankings?limit=1", None, &[]).await.json();
    assert_eq!(top["residents"][0]["rows"][0]["id"], 1);

    for bad in [r#"{"targets":[1],"ops":[{"op":"nonsense"}]}"#, r#"{"ops":[{"op":"kill"}]}"#, r#"not json"#] {
        let r = http(s.port, "POST", "/api/god", Some(bad), &[("Content-Type", "application/json")]).await;
        assert_eq!(r.status, 400, "{bad}: {}", String::from_utf8_lossy(&r.body));
    }
    let everyone = http(s.port, "POST", "/api/god", Some(r#"{"targets":"all","ops":[{"op":"add_cash","uah":10}]}"#), &[("Content-Type", "application/json")]).await;
    assert_eq!(everyone.json()["touched"], 12);
}

#[tokio::test]
async fn news_and_exchange_endpoints() {
    let s = start().await;
    let n = http(s.port, "GET", "/api/news?limit=5", None, &[]).await;
    assert_eq!(n.status, 200);
    assert!(n.json()["items"].is_array());
    let e = http(s.port, "GET", "/api/exchange", None, &[]).await;
    assert_eq!(e.status, 200);
    let j = e.json();
    assert!(j["companies"].is_array() && j["index"]["level"].is_number() && j["market"]["market_cap"].is_number());
    assert_eq!(http(s.port, "GET", "/api/company/999", None, &[]).await.status, 404);
}

#[tokio::test]
async fn adding_a_real_person_over_http() {
    let s = start().await;
    let ok = r#"{"name":"Максим Тестовый","sex":"male","age":34,"district":"podilskyi","profession":"software_developer","about":"Люблю шахматы и бег по утрам."}"#;
    let r = http(s.port, "POST", "/api/people", Some(ok), &[("Content-Type", "application/json")]).await;
    assert_eq!(r.status, 200, "{}", String::from_utf8_lossy(&r.body));
    let id = r.json()["id"].as_u64().unwrap();
    let d = http(s.port, "GET", &format!("/api/resident/{id}"), None, &[]).await.json();
    assert_eq!(d["name"], "Максим Тестовый");
    assert!(d["biography"].as_str().unwrap().contains("шахмат"));
    for bad in [r#"{"name":"","sex":"male","age":30}"#, r#"{"name":"X","sex":"robot","age":30}"#, r#"{"name":"X","sex":"male","age":5}"#, r#"{"sex":"male"}"#] {
        let r = http(s.port, "POST", "/api/people", Some(bad), &[("Content-Type", "application/json")]).await;
        assert_eq!(r.status, 400, "{bad}");
    }
}

async fn http_bytes(port: u16, method: &str, path: &str, body: &[u8], ctype: &str) -> Resp {
    let mut s = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
    let head = format!("{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\nContent-Type: {ctype}\r\nContent-Length: {}\r\n\r\n", body.len());
    s.write_all(head.as_bytes()).await.unwrap();
    s.write_all(body).await.unwrap();
    let mut raw = Vec::new();
    s.read_to_end(&mut raw).await.unwrap();
    let split = raw.windows(4).position(|w| w == b"\r\n\r\n").unwrap();
    let headers = String::from_utf8_lossy(&raw[..split]).to_string();
    let status = headers.split_whitespace().nth(1).unwrap().parse().unwrap();
    let mut body = raw[split + 4..].to_vec();
    if headers.to_lowercase().contains("transfer-encoding: chunked") {
        body = dechunk(&body);
    }
    Resp { status, headers, body }
}

#[tokio::test]
async fn residents_can_have_photos() {
    let s = start().await;
    let png: Vec<u8> = [&[0x89u8, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A][..], &[0u8; 40]].concat();
    let jpg: Vec<u8> = [&[0xFFu8, 0xD8, 0xFF, 0xE0][..], &[1u8; 40]].concat();
    // None yet.
    assert_eq!(http(s.port, "GET", "/api/photo/3", None, &[]).await.status, 404);
    assert_eq!(http(s.port, "GET", "/api/photos", None, &[]).await.json()["photos"], json!({}));
    // Not a picture: refused.
    assert_eq!(http_bytes(s.port, "PUT", "/api/photo/3", b"hello, I am not a picture at all", "image/png").await.status, 415);
    // A PNG is stored and comes back as it was.
    let r = http_bytes(s.port, "PUT", "/api/photo/3", &png, "image/png").await;
    assert_eq!(r.status, 200, "{}", String::from_utf8_lossy(&r.body));
    let g = http(s.port, "GET", "/api/photo/3", None, &[]).await;
    assert_eq!((g.status, g.header("content-type").as_deref(), g.body.clone()), (200, Some("image/png"), png.clone()));
    assert!(http(s.port, "GET", "/api/photos", None, &[]).await.json()["photos"].get("3").is_some());
    // A new picture replaces the old one, whatever its format.
    assert_eq!(http_bytes(s.port, "PUT", "/api/photo/3", &jpg, "image/jpeg").await.status, 200);
    let g = http(s.port, "GET", "/api/photo/3", None, &[]).await;
    assert_eq!((g.header("content-type").as_deref(), g.body), (Some("image/jpeg"), jpg));
    assert_eq!(http(s.port, "GET", "/api/photos", None, &[]).await.json()["photos"].as_object().unwrap().len(), 1);
    // Too large: refused. Removing works and is repeatable.
    let big = vec![0xFFu8; 9 * 1024 * 1024];
    let r = http_bytes(s.port, "PUT", "/api/photo/4", &[&[0xFFu8, 0xD8, 0xFF][..], &big].concat(), "image/jpeg").await;
    assert_eq!(r.status, 413);
    assert_eq!(http(s.port, "DELETE", "/api/photo/3", None, &[]).await.json()["removed"], true);
    assert_eq!(http(s.port, "DELETE", "/api/photo/3", None, &[]).await.json()["removed"], false);
    assert_eq!(http(s.port, "GET", "/api/photo/3", None, &[]).await.status, 404);
}

#[tokio::test]
async fn licensing_receipts_are_opaque_over_http_without_breaking_paging() {
    use aiworld_core::{licensing170 as lic, model::Primitive};
    let dir = tempfile::tempdir().unwrap();
    let db = dir.path().join("world.db");
    let pack = pack_dir();
    // Produce native receipts, not manually inserted fixture rows.
    let (author, operator) = {
        let mut sim = Sim::create(&db, Pack::load(&pack).unwrap(), 170001, 16,
            Brain::new(Box::new(MockMind), CacheMode::Record)).unwrap();
        sim.run_until(sim.world.now.plus_days(14)).unwrap();
        let mut adults = sim.world.residents.values().filter(|r| !r.real && r.alive &&
            r.age(sim.world.now) >= 18 && r.works.is_empty()).map(|r| r.id);
        let author = adults.next().unwrap();
        let operator = adults.next().unwrap();
        let action = sim.act_now(author, "Сочинить стихи", vec![Primitive::CreateWork {
            work: "poem".into(), title: "Фонарщики вымышленного порта".into(),
        }], sim.world.now).unwrap();
        assert!(action.iter().any(|v| v.ok));
        sim.run_until(sim.world.now.plus_days(32)).unwrap();
        assert!(sim.world.residents[&author].works.iter().any(|w| w.id == 1 && w.published.is_some()));
        (author, operator)
    };
    let call = |who, mode| lic::local(&db, &pack, who, mode, true).unwrap();
    let init = call(author, lic::Mode::Init);
    let start = init["minute"].as_i64().unwrap();
    let submit = |who, key: &str, op: Value| {
        let desk = call(who, lic::Mode::Desk);
        let mode = serde_json::from_value(json!({"mode":"submit","request":{
            "key":key, "world":desk["world"], "expected":desk["revision"], "minute":desk["minute"], "op":op
        }})).unwrap();
        call(who, mode)["receipt"]["seq"].as_i64().unwrap()
    };
    let service = json!({"operator":operator, "key":"private-stage-170"});
    let grant = submit(author, "private-grant-170", json!({"op":"grant","terms":{
        "work":1,"service":service,"rights":["show"],"start":start,"end":start+1440,
        "price_minor":7,"author_bp":10000,"team":[],"publisher":null
    }}));
    let sale = submit(operator, "private-use-170", json!({"op":"use","usage":"private-screening-170",
        "grant":grant,"service":service,"right":"show"}));
    let refund = submit(operator, "private-refund-170", json!({"op":"refund","sale":sale}));
    assert_eq!([grant + 1, sale + 1], [sale, refund]);
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let cfg = Config { db, pack, static_dir: None };
    let server = tokio::spawn(serve(cfg, listener));
    let mut after = grant - 1;
    for expected in [grant, sale, refund] {
        let path = format!("/api/events?after={after}&limit=1");
        let r = http(port, "GET", &path, None, &[]).await;
        assert_eq!(r.status, 200);
        let page = r.json();
        assert_eq!(page["events"].as_array().unwrap().len(), 1);
        let row = &page["events"][0];
        assert_eq!(row, &json!({"seq":expected,"t":start,"date":row["date"].as_str().unwrap(),
            "kind":"private_record","subject":null,"payload":{"type":"private_record"}}));
        after = page["last_seq"].as_i64().unwrap();
        assert_eq!(after, expected);
    }
    let path = format!("/api/events?after={after}&limit=1");
    let tail = http(port, "GET", &path, None, &[]).await.json();
    assert_eq!(tail["events"], json!([]));
    assert_eq!(tail["last_seq"], after);
    // Ordinary events remain reachable using the exact cursor returned for the private refund.
    let step = http(port, "POST", "/api/run", Some(r#"{"days":1}"#), &[]).await;
    assert_eq!(step.status, 200);
    let next = http(port, "GET", &path, None, &[]).await.json();
    assert_eq!(next["last_seq"], after + 1);
    assert_ne!(next["events"][0]["kind"], "private_record");
    server.abort();
}
