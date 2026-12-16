use super::*;
use serde_json::{Value, json};

/// Deliberately not Serialize on State/Club. No private fields hidden by CSS.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Board {
    pub world_id: String,
    pub revision: Id,
    pub now_minute: Time,
    pub clubs: Map<Id, Value>,
}
impl Board {
    pub fn intent(
        &self,
        actor: Person,
        request_id: String,
        target: Option<Id>,
        action: Command,
    ) -> Request {
        Request {
            actor,
            request_id,
            target,
            action,
            world_id: self.world_id.clone(),
            expected_revision: self.revision,
            now_minute: self.now_minute,
        }
    }
}

impl Sim {
    /// None is an observer. A session must provide the authenticated principal;
    /// untrusted links may only narrow this result by object ID.
    pub fn community_board(&self, principal: Option<Person>) -> Result<Option<Board>> {
        self.require_current()?;
        let w = &self.world;
        let s = &w.communities;
        let t = w.now;
        if !s.enabled {
            return Ok(None);
        }
        let p = principal.unwrap_or_default();
        if principal.is_some() && !eligible(w, p, t) {
            return Ok(None);
        }
        let mut clubs = Map::new();
        for (&id, c) in &s.clubs {
            // A late release of an earlier draft is the newest publication.
            let mut released = c
                .drafts
                .iter()
                .filter_map(|(&post, d)| {
                    let (when, seq) = d.published?;
                    Some((seq, when, post, &d.text))
                })
                .collect::<Vec<_>>();
            released.sort_unstable_by_key(|(seq, ..)| std::cmp::Reverse(*seq));
            let posts=released.into_iter().take(32).map(|(seq,when,post,text)|
                json!({"id":post,"source_seq":seq,"created_minute":when,"text":text})
            ).collect::<Vec<_>>();
            let mut v = json!({"channel":{"service_key":"telegram","name":c.name,
                "subscribers":c.subscribers.len(),"following":c.subscribers.contains(&p),"posts":posts}});
            if c.invitation(w, p, t) {
                v["invited"] = json!(true);
            }
            if c.member(w, p, t) {
                let comments=c.comments.iter().rev().take(64).map(|(seq,(post,author,text))|
                    json!({"id":seq,"post":post,"author":author,"text":text})).collect::<Vec<_>>();
                v["discussion"] = json!({"members":c.members.len(),"city":c.city,"comments":comments,
                    "role":if c.owner==p {"owner"} else if c.staff(p) {"moderator"} else {"member"}});
                if c.staff(p) {
                    let drafts=c.drafts.iter().rev().filter(|(_,d)|d.published.is_none()&&(p==c.owner||d.writer==p)).take(32)
                        .map(|(seq,d)|json!({"id":seq,"text":d.text,"writer":d.writer,"release":d.release})).collect::<Vec<_>>();
                    v["editorial"] = json!(drafts);
                }
                if c.voice.contains(&p) {
                    v["room"] = json!({"service_key":"discord","voice":true});
                }
                let mut meetings = Map::new();
                for (&seq, m) in c.meetings.iter().rev() {
                    if (m.voice && !c.voice.contains(&p))
                        || (!m.invited.contains(&p) && !c.staff(p))
                    {
                        continue;
                    }
                    let mut info = json!({"title":m.title,"start_minute":m.slot.start,"duration_minutes":m.slot.minutes,
                        "voice":m.voice,"invited":m.invited.contains(&p),"answer":m.replies.get(&p),
                        "accepted":m.replies.values().filter(|a|**a==Answer::Yes).count()});
                    match &m.closed {
                        None => {
                            info["status"] = json!("scheduled");
                        }
                        Some(Outcome::Cancelled(by)) => {
                            info["status"] = json!("cancelled");
                            info["source_seq"] = json!(by);
                        }
                        Some(Outcome::Started(by, here)) => {
                            info["status"] = json!("started");
                            info["source_seq"] = json!(by);
                            info["attendance"] = json!(here.len());
                            info["present"] = json!(here.contains(&p));
                        }
                    }
                    meetings.insert(seq, info);
                    if meetings.len() == 32 {
                        break;
                    }
                }
                v["events"] = json!(meetings);
            }
            clubs.insert(id, v);
        }
        self.require_current()?;
        Ok(Some(Board {
            world_id: s.scope.clone(),
            revision: s.revision,
            now_minute: t,
            clubs,
        }))
    }
}
