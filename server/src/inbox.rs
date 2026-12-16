//! Read-only observer projection. Desktop supplies the active save ID.
//! There is deliberately no principal, account or permission in client input.
use super::{ApiError, AppState, Json, State, StatusCode};
use aiworld_core::{
    inbox::{self, Key, Priority, Scope, Source, Topic, Viewer},
    world::{PostRec, World},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::atomic::Ordering;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    world_id: String,
    now_minutes: i64,
    digest: String,
    start: u16,
    end: u16,
    source: Option<u32>,
    #[serde(default)]
    verify: bool,
}

type Failure = (StatusCode, String);

fn stale() -> Failure {
    (
        StatusCode::CONFLICT,
        "Обновите мир и откройте входящие заново".into(),
    )
}

/// On R6 this collection is public-only, unlike the event log, messages
/// and dossier. Do not infer access to a newer private network by post ID.
fn visible(w: &World, p: &PostRec) -> bool {
    p.id > 0
        && p.author > 0
        && p.at <= w.now
        && p.at.0 >= 0
        && p.at >= w.now.plus_days(-30)
        && w.residents.contains_key(&p.author)
}

fn read(w: &World, req: Request) -> Result<Value, Failure> {
    if req.now_minutes != w.now.0 || req.digest != format!("{:016x}", w.digest()) {
        return Err(stale());
    }
    if req.start >= 1440 || req.end >= 1440 {
        return Err((StatusCode::BAD_REQUEST, "Проверьте тихие часы".into()));
    }
    let mut out = json!({"world_id":req.world_id,"now_minutes":w.now.0,"digest":req.digest});
    if let Some(id) = req.source {
        // Reject ambiguous IDs rather than opening a different occurrence.
        let mut matches = w.posts.iter().filter(|p| p.id == id);
        let post = matches.next().filter(|p| visible(w, p)).ok_or_else(stale)?;
        if matches.next().is_some() {
            return Err(stale());
        }
        if !req.verify {
            out["post"] = json!({"id":post.id,"author":post.author,"topic":post.topic,
                "date":post.at.to_string(),"text":post.text});
        }
    } else if !req.verify {
        let observer = Scope {
            world_id: &req.world_id,
            viewer: Viewer::Observer,
        };
        let groups = inbox::collect(observer, w.now, &w.posts, |p| {
            if !visible(w, p) {
                return None;
            }
            let priority = if w.residents[&p.author].observed == Some(true) {
                Priority::Important
            } else {
                Priority::Normal
            };
            let key = Key {
                priority,
                deadline: None,
                author: Some(p.author.into()),
                topic: Topic::Public(p.topic.clone()),
            };
            let source = Source {
                kind: inbox::Kind::Post,
                ticket: p.id.into(),
                at: p.at.0,
                count: 1,
            };
            Some((observer, key, source))
        })
        .map_err(|_| stale())?;
        out["groups"] = json!(groups);
        out["quiet"] = json!(inbox::quiet(w.now, req.start.into(), req.end.into()));
        out["limited"] = json!(w.post_count as usize > w.posts.len());
    }
    Ok(out)
}

pub(super) async fn api(
    State(s): State<AppState>,
    Json(req): Json<Request>,
) -> Result<Json<Value>, ApiError> {
    if s.world_id.as_deref() != Some(&req.world_id)
        || req.world_id.is_empty()
        || s.running.load(Ordering::SeqCst)
    {
        let (code, msg) = stale();
        return Err(ApiError(code, msg));
    }
    Ok(Json(
        s.query(Box::new(move |sim| read(&sim.world, req))).await?,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use aiworld_core::time::SimTime;
    #[test]
    fn no_elevation_or_fabricated_source() {
        let w = World::default();
        let mut data = json!({"world_id":"w","digest":format!("{:016x}",w.digest()),"now_minutes":0,"source":123,"start":0,"end":0});
        assert_eq!(
            read(&w, serde_json::from_value(data.clone()).unwrap())
                .unwrap_err()
                .0,
            StatusCode::CONFLICT
        );
        data["principal"] = json!(1);
        assert!(serde_json::from_value::<Request>(data).is_err());
        let post = PostRec {
            id: 1,
            author: 2,
            text: String::new(),
            topic: String::new(),
            likes: 0,
            comments: 0,
            at: SimTime(1),
        };
        assert!(!visible(&w, &post));
    }
}
