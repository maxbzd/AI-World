//! Read models contain neither raw events nor a list of voters.
//! Search is a live projection, not a cache of previously readable texts.
use super::*;
use serde_json::{Value, json};

const PAGE: usize = 50;

#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Sort {
    Top,
    New,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Query {
    Sections {
        service: Service,
        #[serde(default)]
        offset: usize,
    },
    Inbox {
        #[serde(default)]
        offset: usize,
    },
    Search {
        service: Service,
        text: String,
        order: Sort,
        #[serde(default)]
        offset: usize,
    },
    Browse {
        section: Id,
        archive: bool,
        order: Sort,
        #[serde(default)]
        offset: usize,
    },
    Open {
        thread: Id,
        archive: bool,
        order: Sort,
        #[serde(default)]
        offset: usize,
    },
    Mine {
        reply: Id,
    },
}

fn status(archive: bool) -> Status {
    if archive {
        Status::Archived
    } else {
        Status::Open
    }
}

impl Forums {
    fn sorted(&self, mut ids: Vec<Id>, order: Sort, offset: usize) -> Vec<Id> {
        ids.sort_unstable_by_key(|&id| {
            let p = &self.posts[&id];
            match order {
                Sort::Top => (-p.score, std::cmp::Reverse(id)),
                Sort::New => (0, std::cmp::Reverse(id)),
            }
        });
        ids.into_iter().skip(offset).take(PAGE).collect()
    }
    fn card(&self, id: Id, viewer: Option<ResidentId>) -> Value {
        let p = &self.posts[&id];
        let s = &self.sections[&p.section];
        let t = &self.threads[&p.thread];
        let mut val = json!({"id":id,"section":p.section,"service_key":s.service,"author":p.author,
            "at_minute":p.at.0,"thread":p.thread,"parent_id":p.parent,"depth":p.depth,
            "text":p.text,"status":t.status,"total_minor":p.total_minor});
        if p.parent.is_none() {
            val["batch"] = json!(t.batch);
            val["accepted_reply"] = json!(t.accepted);
            val["reply_count"] = json!(t.replies.len());
        }
        if s.service == Service::Reddit {
            val["score"] = json!(p.score);
            if let Some(me) = viewer {
                val["my_vote"] = json!(p.votes.get(&me).copied().unwrap_or(0));
            }
        }
        val
    }
    fn section_card(id: Id, s: &Section, viewer: Option<ResidentId>) -> Value {
        json!({"id":id,"title":s.title,"service_key":s.service,
            "rules":s.rules,"rules_version":s.revision,
            "can_moderate":viewer.is_some_and(|v|s.moderates(v)),
            "owner":s.owner})
    }
    pub(super) fn view(
        &self,
        session: &Session,
        viewer: Option<ResidentId>,
        query: Query,
    ) -> anyhow::Result<Value> {
        let none = || anyhow::anyhow!(UNAVAILABLE);
        match query {
            Query::Sections { service, offset } => {
                let sections: Vec<_> = self
                    .sections
                    .iter()
                    .filter(|(_, s)| s.service == service && s.reads(viewer))
                    .skip(offset)
                    .take(PAGE)
                    .map(|(&id, s)| Self::section_card(id, s, viewer))
                    .collect();
                Ok(json!({"sections":sections}))
            }
            Query::Inbox { offset } => {
                let me = viewer.ok_or_else(none)?;
                let invitations:Vec<_>=self.sections.iter().filter_map(|(&id,s)|{
                    let invitation=s.invitations.get(&me)?;
                    Some(json!({"invitation":invitation,"section":id,"service_key":s.service,"title":s.title}))
                }).skip(offset).take(PAGE).collect();
                Ok(json!({"invitations":invitations}))
            }
            Query::Search {
                service,
                text,
                order,
                offset,
            } => {
                anyhow::ensure!(text_valid(&text, 160), "invalid_search");
                let q = text.trim().to_lowercase();
                let hits = self
                    .posts
                    .iter()
                    .filter_map(|(&id, p)| {
                        let s = &self.sections[&p.section];
                        (s.service == service
                            && !s.rules.members_only
                            && self.post(id, viewer, Status::Open).is_ok()
                            && p.text.to_lowercase().contains(&q))
                        .then_some(id)
                    })
                    .collect();
                let hits: Vec<_> = self
                    .sorted(hits, order, offset)
                    .into_iter()
                    .map(|id| self.card(id, viewer))
                    .collect();
                Ok(json!({"hits":hits}))
            }
            Query::Browse {
                section,
                archive,
                order,
                offset,
            } => {
                let s = self.section(section, viewer).map_err(anyhow::Error::msg)?;
                let ids = self
                    .threads
                    .iter()
                    .filter_map(|(&id, t)| {
                        (self.posts[&id].section == section && t.status == status(archive))
                            .then_some(id)
                    })
                    .collect();
                let threads: Vec<_> = self
                    .sorted(ids, order, offset)
                    .into_iter()
                    .map(|id| self.card(id, viewer))
                    .collect();
                Ok(json!({"section":Self::section_card(section,s,viewer),"threads":threads}))
            }
            Query::Open {
                thread,
                archive,
                order,
                offset,
            } => {
                let p = self
                    .post(thread, viewer, status(archive))
                    .map_err(anyhow::Error::msg)?;
                anyhow::ensure!(p.parent.is_none(), UNAVAILABLE);
                let ids = self.threads[&thread].replies.iter().copied().collect();
                let replies: Vec<_> = self
                    .sorted(ids, order, offset)
                    .into_iter()
                    .map(|id| self.card(id, viewer))
                    .collect();
                Ok(
                    json!({"section":Self::section_card(p.section,&self.sections[&p.section],viewer),
                    "question":self.card(thread,viewer),"replies":replies}),
                )
            }
            Query::Mine { reply } => {
                let me = viewer.ok_or_else(none)?;
                self.post(reply, viewer, Status::Open)
                    .or_else(|_| self.post(reply, viewer, Status::Archived))
                    .map_err(anyhow::Error::msg)?;
                let seq = self.checked.get(&(me, reply)).ok_or_else(none)?;
                let record = session.record(*seq)?;
                let Action::Verify { method, .. } = record.request.payload else {
                    return Err(none());
                };
                let proof = record.proof.ok_or_else(none)?;
                let Change::Session { entry, .. } = proof.practice else {
                    return Err(none());
                };
                Ok(
                    json!({"reply":reply,"proof_seq":seq,"method":method,"at_minute":record.at.0,
                    "agrees":proof.agrees,"computed_minor":proof.computed_minor,"skill":entry.subject,
                    "change":entry.change,"minutes":entry.minutes,"note":entry.note}),
                )
            }
        }
    }
}
