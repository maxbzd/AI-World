use super::*;
use serde_json::{Value, json};

/// No author, reviewer, drafts, private notes, question or unapproved quotes.
#[derive(Debug, Serialize, PartialEq)]
pub struct Edition {
    pub title: String,
    pub editorial_copy: String,
    pub version: u32,
    pub published_seq: i64,
    pub at_minute: i64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub previous_seq: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub correction: Option<String>,
    pub comment_status: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub public_quote: Option<String>,
}
#[derive(Debug, Serialize, PartialEq)]
pub struct Article {
    pub outlet: i64,
    pub name: String,
    pub article: i64,
    pub current: Edition,
}

#[derive(Debug, Serialize, PartialEq)]
pub struct FactGroup {
    pub source: Source,
    pub fact: &'static str,
    pub at_minute: i64,
    pub articles: Vec<Article>,
}
#[derive(Debug, Serialize, PartialEq)]
pub struct Snapshot {
    pub world_id: String,
    pub seed: String,
    pub revision: i64,
    pub now_minutes: i64,
    pub groups: Vec<FactGroup>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub desk: Vec<Value>,
}

impl Snapshot {
    /// Join only onto EXISTING №46 cards. No fabricated card, replacement text,
    /// copied private fields, inferred identity, new rank, or changed comparison period.
    /// Host supplies a current same-snapshot digest, never arbitrary client JSON.
    fn for_digest(&self, d: &Value) -> Result<Vec<Value>> {
        ensure!(
            d["world_id"] == self.world_id
                && d["seed"] == self.seed
                && d["now_minutes"] == self.now_minutes,
            "wrong digest snapshot"
        );
        let mut out = vec![];
        for (index, card) in d["cards"]
            .as_array()
            .ok_or_else(|| anyhow::anyhow!("expected cards"))?
            .iter()
            .enumerate()
        {
            if card["kind"] != "firm" {
                continue;
            }
            for group in &self.groups {
                if card["id"] != group.source.firm || group.articles.is_empty() {
                    continue;
                }
                if card["sources"].as_array().is_some_and(|refs| {
                    refs.iter().any(|src| {
                        src["fact"] == "opened" && src["seq"] == group.source.seq.to_string()
                    })
                }) {
                    out.push(json!({"card_index":index,"source":group.source,"editorial":group.articles}));
                }
            }
        }
        Ok(out)
    }
}

pub(super) fn snapshot(
    w: &World,
    world_id: &str,
    actor: Option<u32>,
    days: Option<u8>,
) -> Result<Snapshot> {
    ensure!(days.is_none_or(|n| (1..=31).contains(&n)), "invalid days");
    let from = days.map(|n| SimTime(w.now.0 - w.now.minute_of_day()).plus_days(1 - i64::from(n)));
    let s = &w.press;
    let mut desk = Vec::new();
    let mut groups = BTreeMap::new();
    for (&source, fact) in &s.sources {
        if !s.visible(w, source, w.now) || from.is_some_and(|b| fact.at < b) {
            continue;
        }
        groups.insert(
            source,
            FactGroup {
                source,
                fact: "opened",
                at_minute: fact.at.0,
                articles: vec![],
            },
        );
    }
    for (&id, o) in &s.outlets {
        if !o.closed && actor.is_some_and(|a| a == o.owner || a == o.reviewer) {
            desk.push(json!({"outlet":id,"name":o.name,"role":if actor==Some(o.owner){"owner"}else{"reviewer"}}));
        }
    }
    for (&id, f) in &s.files {
        let Ok((_, o)) = s.file(id) else { continue };
        let Some(group) = groups.get_mut(&f.source) else {
            continue;
        };
        if let Some(a) = actor {
            if a == o.owner || a == o.reviewer {
                let draft = f.draft.as_ref().map(|d| {
                    json!({"seq":d.seq,"title":d.title,"copy":d.copy,
                    "correction":d.correction,"approval":d.approval})
                });
                desk.push(
                    json!({"outlet":f.outlet,"article":id,"notes":f.notes,"source":f.source,
                    "question":f.question,"answered":f.answer.is_some(),"public_quote":f.answer,
                    "draft":draft}),
                );
            } else if a == s.sources[&f.source].founder && f.question.is_some() {
                desk.push(
                    json!({"outlet":f.outlet,"name":o.name,"article":id,"source":f.source,
                    "question":f.question,"answered":f.answer.is_some(),"public_quote":f.answer}),
                );
            }
        }
        if let Some(v) = &f.release {
            let quote = f.answer.clone().flatten();
            group.articles.push(Article {
                outlet: f.outlet,
                name: o.name.clone(),
                article: id,
                current: Edition {
                    title: v.edited.title.clone(),
                    editorial_copy: v.edited.copy.clone(),
                    version: v.version,
                    published_seq: v.seq,
                    at_minute: v.at.0,
                    previous_seq: v.previous,
                    correction: v.edited.correction.clone(),
                    comment_status: if quote.is_some() {
                        "on_record"
                    } else {
                        "declined"
                    },
                    public_quote: quote,
                },
            });
        }
    }
    Ok(Snapshot {
        world_id: world_id.to_string(),
        seed: w.seed.to_string(),
        revision: s.revision,
        now_minutes: w.now.0,
        groups: groups.into_values().collect(),
        desk,
    })
}

/// Reference suitable for a №102 block. Store this, never a duplicate article body.
#[derive(Debug, Serialize, Deserialize, PartialEq, Eq, Clone)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub world_id: String,
    pub source: Source,
    pub article: i64,
    pub version: u32,
    pub published_seq: i64,
}
impl Article {
    pub fn link(&self, world_id: &str, source: Source) -> Link {
        Link {
            world_id: world_id.to_owned(),
            source,
            article: self.article,
            version: self.current.version,
            published_seq: self.current.published_seq,
        }
    }
}
impl crate::sim::Sim {
    /// Visibility is checked again even if the calling page remains published.
    pub fn press_open(&self, access: Access<'_>, link: &Link) -> Result<Option<Article>> {
        let current = self.press_snapshot(access, None)?;
        if current.world_id != link.world_id {
            return Ok(None);
        }
        Ok(current
            .groups
            .into_iter()
            .find(|g| g.source == link.source)
            .and_then(|g| {
                g.articles.into_iter().find(|a| {
                    a.article == link.article
                        && a.current.version == link.version
                        && a.current.published_seq == link.published_seq
                })
            }))
    }

    /// №46 passes only its existing public summary. Always recheck current claims.
    pub fn press_coverage(&self, access: Access<'_>, digest: &Value) -> Result<Vec<Value>> {
        self.press_snapshot(access, None)?.for_digest(digest)
    }
}
