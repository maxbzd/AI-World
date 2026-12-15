use super::*;
use crate::settings::{Settings, apply_patch, describe};
use serde_json::json;
use std::{
    io::{Read, Write},
    net::TcpListener,
};

const KEY: &str = "local-deepgram-fixture";
const AUDIO: &[u8] = b"\x1aE\xdf\xa3synthetic-webm-header";

#[test]
fn speech_key_stays_in_session_and_never_in_the_mind_pool() {
    let mut s = Settings::default();
    for bad in [
        json!({"DEEPGRAM_API_KEY_2":KEY}),
        json!({"DEEPGRAM_API_KEY":"a b"}),
    ] {
        assert!(apply_patch(&mut s, &json!({"keys":bad})).is_err());
        assert!(s.deepgram_key.is_empty());
    }
    apply_patch(&mut s, &json!({"keys":{(SLOT):KEY}})).unwrap();
    assert!(s.keys.is_empty());
    let settings = describe(
        &std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../providers.toml"),
        &s,
    )
    .unwrap();
    assert_eq!(settings["deepgram_ready"], true);
    assert!(!settings.to_string().contains(KEY));
    assert!(!serde_json::to_string(&s).unwrap().contains(KEY));
    apply_patch(&mut s, &json!({"keys":{(SLOT):""}})).unwrap();
    assert!(s.deepgram_key.is_empty());
}

#[test]
fn invalid_capture_never_needs_an_endpoint() {
    let big = vec![0; LIMIT + 1];
    for (key, format, audio) in [
        ("", "audio/webm", AUDIO),
        (KEY, "audio/webm", &[]),
        (KEY, "audio/webm", big.as_slice()),
        (KEY, "audio/ogg", AUDIO),
        (KEY, "application/json", AUDIO),
    ] {
        let err =
            exchange("", key, Language::Ru, format, audio, Duration::from_secs(1)).unwrap_err();
        assert!(err.0.is_client_error());
    }
}

fn fake(lang: Language, status: u16, body: &str, delay: bool) -> Result<String, ApiError> {
    let socket = TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/v1/listen", socket.local_addr().unwrap());
    let reply = format!(
        "HTTP/1.1 {status} Fixture\r\nLocation: /unexpected\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}",
        body.len()
    );
    let server = std::thread::spawn(move || {
        let (mut stream, _) = socket.accept().unwrap();
        stream
            .set_read_timeout(Some(Duration::from_secs(3)))
            .unwrap();
        let mut request = vec![];
        while !request.ends_with(AUDIO) {
            let mut buf = [0; 2048];
            let n = stream.read(&mut buf).unwrap();
            assert_ne!(n, 0);
            request.extend_from_slice(&buf[..n]);
        }
        let headers =
            String::from_utf8_lossy(&request[..request.len() - AUDIO.len()]).to_lowercase();
        assert!(headers.starts_with(&format!(
            "post /v1/listen?model=nova-3&language=multi&{}&smart_format=true&mip_opt_out=true ",
            lang.hints()
        )));
        assert!(headers.contains("content-type: audio/webm"));
        assert!(headers.contains(&format!("authorization: token {KEY}")));
        if delay {
            std::thread::sleep(Duration::from_millis(320));
        }
        let _ = stream.write_all(reply.as_bytes());
    });
    let result = exchange(
        &url,
        KEY,
        lang,
        "audio/webm",
        AUDIO,
        Duration::from_millis(if delay { 150 } else { 3000 }),
    );
    server.join().unwrap();
    result
}

#[test]
fn loopback_uses_one_recording_and_preserves_mixed_speech() {
    let expected = "Софія, 32 роки. Нет, поправка: 33.";
    let response = json!({"results":{"channels":[{"alternatives":[{"transcript":expected}]}]}});
    for lang in [Language::Ru, Language::Uk, Language::Multi] {
        assert_eq!(
            fake(lang, 200, &response.to_string(), false)
                .ok()
                .as_deref(),
            Some(expected)
        );
    }
}

#[test]
fn fail_closed_on_redirect_quota_delay_key_echo_empty_and_malformed_data() {
    for code in [301, 307, 401, 402, 403, 429, 500] {
        let error = fake(Language::Uk, code, KEY, false).unwrap_err();
        assert!(!error.1.contains(KEY));
        if code == 429 {
            assert_eq!(error.0, StatusCode::TOO_MANY_REQUESTS);
        }
    }
    for text in ["", KEY, "bad\u{202e}text", &"я".repeat(6001)] {
        let response = json!({"results":{"channels":[{"alternatives":[{"transcript":text}]}]}});
        assert!(fake(Language::Ru, 200, &response.to_string(), false).is_err());
    }
    assert!(fake(Language::Ru, 200, "{", false).is_err());
    assert!(fake(Language::Ru, 200, "{}", true).is_err());
}
