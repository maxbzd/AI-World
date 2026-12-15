//! Loopback only. The production URL is a constant, not a runtime setting.
use super::*;
use axum::{
    Router,
    body::Bytes,
    http::{HeaderMap, Method, Uri},
    response::{IntoResponse, Response},
};
use std::collections::VecDeque;

const FAKE: &str = "synthetic-writer-key";
const IDEA: &str = "Кондитер. Рецепт отца потерян, а торт нужен к субботе.";
const DRAFT: &str = "К пятнице от тетради осталась только синяя обложка.";

fn brief() -> Brief {
    Brief {
        field: "portrait.biography".into(),
        brief: IDEA.into(),
        consent: true,
    }
}

fn free() -> Value {
    json!({"name":MODEL, "enabled":true, "type":"llm", "model_card":{
        "base_price":null, "reasoning_price":null, "prompt_token_price":"0",
        "completion_token_price":"0",
        "price_formula":"usage.prompt_tokens * 0 / 1000000 + usage.completion_tokens * 0 / 1000000"
    }})
}

fn completion() -> Value {
    json!({"model":MODEL,"choices":[{"message":{"role":"assistant","content":DRAFT},"finish_reason":"stop"}]})
}

#[test]
fn brief_is_explicit_bounded_and_not_a_chat_or_image_request() {
    for bad in [
        "",
        "  ",
        "user@example.org",
        "https://example.org",
        "+38 (044) 000 00 00",
        FAKE,
        &"я".repeat(1001),
    ] {
        assert!(
            Brief {
                brief: bad.into(),
                ..brief()
            }
            .body(FAKE)
            .is_err()
        );
    }
    assert!(
        Brief {
            consent: false,
            ..brief()
        }
        .body(FAKE)
        .is_err()
    );
    assert!(
        Brief {
            field: "portrait.secrets".into(),
            ..brief()
        }
        .body(FAKE)
        .is_err()
    );
    for k in [
        "history",
        "model",
        "person",
        "image_model",
        "url",
        "messages",
        "key",
        "scene",
    ] {
        assert!(
            serde_json::from_value::<Brief>(
                json!({"field":"portrait.biography","brief":IDEA,"consent":true,(k):"extra"})
            )
            .is_err()
        );
    }
    for field in [
        "portrait.biography",
        "portrait.headline",
        "portrait.personality.summary",
        "portrait.personality.speech_style",
        "portrait.history.career",
    ] {
        assert!(
            Brief {
                field: field.into(),
                ..brief()
            }
            .body(FAKE)
            .is_ok()
        );
    }
}

#[test]
fn reject_changed_prices_unknown_formulas_aliases_and_disabled_models() {
    assert!(is_free(&free()));
    for key in [
        "base_price",
        "prompt_token_price",
        "completion_token_price",
        "reasoning_price",
        "price_formula",
    ] {
        for price in [
            json!("0.000000000001"),
            json!("0+1"),
            json!(0.2),
            json!(false),
        ] {
            let mut info = free();
            info["model_card"][key] = price;
            assert!(!is_free(&info));
        }
    }
    for key in [
        "prompt_token_price",
        "completion_token_price",
        "price_formula",
    ] {
        let mut info = free();
        info["model_card"][key] = Value::Null;
        assert!(!is_free(&info));
    }
    for (key, changed) in [
        ("enabled", json!(false)),
        ("name", json!("deepseek/deepseek-v4.1-flash")),
        ("type", json!("image")),
    ] {
        let mut info = free();
        info[key] = changed;
        assert!(!is_free(&info));
    }
}

#[test]
fn reject_mismatched_or_unusable_output_without_echo() {
    for (pointer, changed) in [
        ("/model", json!("deepseek/deepseek-v4-flash:free")),
        ("/model", json!("deepseek/deepseek-v4.1-flash")),
        ("/model", Value::Null),
        ("/choices/0/finish_reason", json!("length")),
        ("/choices/0/message/role", json!("tool")),
        ("/choices/0/message/content", json!("  ")),
        ("/choices/0/message/content", json!("No translation")),
        (
            "/choices/0/message/content",
            json!("<think>Приватное</think>"),
        ),
        ("/choices/0/message/content", json!("я".repeat(2001))),
        (
            "/choices/0/message/content",
            json!(format!("Секрет: {FAKE}")),
        ),
    ] {
        let mut response = completion();
        *response.pointer_mut(pointer).unwrap() = changed;
        let err = text(&response, FAKE).err().unwrap();
        assert!(!err.1.contains(FAKE));
    }
}

#[test]
fn local_spacing_and_daily_reset() {
    let now = Instant::now();
    let mut q = Budget {
        day: 2,
        used: 199,
        next: Some(now + GAP),
    };
    assert!(q.check(2, now + Duration::from_millis(2999)).is_err());
    assert!(q.check(2, now + Duration::from_secs(3)).is_ok());
    q.used += 1;
    assert!(q.check(2, now + Duration::from_secs(120)).is_err());
    assert!(q.check(3, now + Duration::from_secs(120)).is_ok());
    assert_eq!(q.used, 0);
}

type ResultBody = Result<Value, (u16, String)>;

#[derive(Default)]
struct Fixture {
    replies: VecDeque<(u16, Value)>,
    calls: Vec<(String, Vec<u8>)>,
}

async fn fake(
    State(state): State<Arc<Mutex<Fixture>>>,
    method: Method,
    uri: Uri,
    headers: HeaderMap,
    bytes: Bytes,
) -> Response {
    assert_eq!(headers["authorization"], format!("Bearer {FAKE}"));
    let (status, body) = {
        let mut state = state.lock().unwrap();
        state
            .calls
            .push((format!("{method} {uri}"), bytes.to_vec()));
        state.replies.pop_front().unwrap_or((500, Value::Null))
    };
    if status == 408 {
        tokio::time::sleep(Duration::from_secs(2)).await;
    }
    (
        StatusCode::from_u16(status).unwrap(),
        [("location", "/must-not-follow"), ("retry-after", "75")],
        Json(body),
    )
        .into_response()
}

async fn run(
    key: &'static str,
    request: Option<Brief>,
    steps: Vec<(u16, Value)>,
) -> (ResultBody, Fixture, Budget) {
    let fixture = Arc::new(Mutex::new(Fixture {
        replies: steps.into(),
        ..Default::default()
    }));
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}/v1", listener.local_addr().unwrap());
    let app = Router::new().fallback(fake).with_state(fixture.clone());
    let serving = tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    let (result, budget) = tokio::task::spawn_blocking(move || {
        let mut budget = Budget::default();
        let result = exchange(&url, key, request, &mut budget, Duration::from_millis(500))
            .map(|v| v.0)
            .map_err(|e| (e.0.as_u16(), e.1));
        (result, budget)
    })
    .await
    .unwrap();
    serving.abort();
    let captured = std::mem::take(&mut *fixture.lock().unwrap());
    (result, captured, budget)
}

#[tokio::test]
async fn one_verified_generation_no_implicit_context() {
    assert_eq!(BASE, "https://api.sandbase.ai/v1");
    let (result, fixture, budget) = run(
        FAKE,
        Some(brief()),
        vec![(200, free()), (200, completion())],
    )
    .await;
    assert_eq!(result.unwrap(), json!({"text":DRAFT}));
    assert_eq!(budget.used, 1);
    assert_eq!(fixture.calls.len(), 2);
    assert_eq!(
        fixture.calls[0].0,
        "GET /v1/models/deepseek/deepseek-v4.1-flash:free"
    );
    assert!(fixture.calls[0].1.is_empty());
    assert_eq!(fixture.calls[1].0, "POST /v1/chat/completions");
    let body: Value = serde_json::from_slice(&fixture.calls[1].1).unwrap();
    assert_eq!(body.as_object().unwrap().len(), 3);
    assert_eq!(body["model"], "deepseek/deepseek-v4.1-flash:free");
    assert_eq!(body["max_tokens"], 2048);
    assert_eq!(body["messages"].as_array().unwrap().len(), 2);
    assert_eq!(body["messages"][0]["role"], "system");
    assert_eq!(body["messages"][1], json!({"role":"user","content":IDEA}));
    assert!(!body.to_string().contains(FAKE));
}

#[tokio::test]
async fn check_is_metadata_only_and_missing_consent_or_key_never_connects() {
    let (result, fixture, budget) = run(FAKE, None, vec![(200, free())]).await;
    assert_eq!(result.unwrap(), json!({"ok":true}));
    assert_eq!(fixture.calls.len(), 1);
    assert_eq!(budget.used, 0);
    for (key, request) in [
        ("", Some(brief())),
        ("", None),
        (
            FAKE,
            Some(Brief {
                consent: false,
                ..brief()
            }),
        ),
    ] {
        let (result, fixture, _) = run(key, request, vec![]).await;
        assert_eq!(result.unwrap_err().0, 400);
        assert!(fixture.calls.is_empty());
    }
}

#[tokio::test]
async fn catalog_failure_never_sends_the_prompt_or_follows_redirects() {
    let mut paid = free();
    paid["model_card"]["price_formula"] = json!("usage.prompt_tokens * 0.1");
    for step in [
        (200, paid),
        (200, Value::Null),
        (302, json!(FAKE)),
        (401, json!(FAKE)),
        (503, json!(FAKE)),
    ] {
        let (result, fixture, budget) = run(FAKE, Some(brief()), vec![step]).await;
        assert!(!result.unwrap_err().1.contains(FAKE));
        assert_eq!(fixture.calls.len(), 1);
        assert_eq!(budget.used, 0);
    }
}

#[tokio::test]
async fn errors_do_not_echo_the_credential_retry_or_switch_to_paid() {
    for code in [307, 401, 402, 403, 404, 429, 500, 503] {
        let (result, fixture, budget) = run(
            FAKE,
            Some(brief()),
            vec![(200, free()), (code, json!({"error":FAKE}))],
        )
        .await;
        let error = result.unwrap_err().1;
        assert!(error.contains(&code.to_string()) && !error.contains(FAKE));
        assert_eq!(fixture.calls.len(), 2);
        assert_eq!(budget.used, 1);
        if code == 429 {
            assert!(budget.next.unwrap() > Instant::now() + Duration::from_secs(70));
        }
    }
    let daily = json!({"error":format!("Free model daily limit reached: {FAKE}")});
    let (result, _, budget) = run(FAKE, Some(brief()), vec![(200, free()), (429, daily)]).await;
    assert!(!result.unwrap_err().1.contains(FAKE));
    assert_eq!(budget.used, DAILY_LIMIT);
}

#[tokio::test]
async fn timed_out_attempt_is_not_repeated() {
    let (result, fixture, budget) =
        run(FAKE, Some(brief()), vec![(200, free()), (408, Value::Null)]).await;
    assert_eq!(result.unwrap_err().0, 504);
    assert_eq!(budget.used, 1);
    assert_eq!(fixture.calls.len(), 2);
}

#[test]
fn sandbase_is_session_only_and_never_a_resident_or_fallback() {
    use crate::settings::{Settings, apply_patch, describe, effective};
    let providers =
        || std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../providers.toml");
    let mut s = Settings::default();
    let key = "synthetic-writer-key";
    assert_eq!(describe(&providers(), &s).unwrap()["sandbase_ready"], false);
    for bad in [
        json!({"SANDBASE_API_KEY_2":key}),
        json!({"SANDBASE_API_KEY":"two words"}),
    ] {
        assert!(apply_patch(&mut s, &json!({"keys":bad})).is_err());
        assert!(s.sandbase_key.is_empty());
    }
    apply_patch(
        &mut s,
        &json!({"keys":{"SANDBASE_API_KEY":key}, "mode":"models", "paid_ok":true}),
    )
    .unwrap();
    assert!(s.keys.is_empty());
    assert_eq!(s.sandbase_key, key);
    assert!(effective(&providers(), &s).unwrap().is_empty());
    let info = describe(&providers(), &s).unwrap();
    assert_eq!(info["sandbase_ready"], true);
    assert!(!info.to_string().contains(key));
    let disk = serde_json::to_string(&s).unwrap();
    assert!(!disk.contains(key));
    assert!(
        serde_json::from_str::<Settings>(&disk)
            .unwrap()
            .sandbase_key
            .is_empty()
    );
    apply_patch(&mut s, &json!({"keys":{"SANDBASE_API_KEY":""}})).unwrap();
    assert!(s.sandbase_key.is_empty());
}
