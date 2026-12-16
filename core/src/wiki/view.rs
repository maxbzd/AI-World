//! The notebook is never part of the public projection. A rendered card,
//! opened source link or version comparison causes no simulation event.
use super::*;
use crate::sim::Sim;
use anyhow::{Result, ensure};
use serde_json::{Value, json};

impl Lookup<'_> {
    fn detail(&self, p: &Article) -> Value {
        let mut links = BTreeSet::new();
        let mut versions = Vec::new();
        for v in &p.versions {
            if !self.visible(v) {
                continue;
            }
            let mut roots = BTreeSet::new();
            for c in &v.citations {
                links.insert(c.source);
                if let Some(info) = self.resolve(c.source) {
                    roots.insert(info.root);
                }
            }
            versions.push(json!({"edition":v,"roots":roots.len()}));
        }
        let comments: Vec<_> = p
            .comments
            .iter()
            .filter(|c| {
                let visible = p.version(c.target.version).is_some_and(|v| self.visible(v))
                    && self.resolve(c.citation.source).is_some();
                if visible {
                    links.insert(c.citation.source);
                }
                visible
            })
            .collect();
        let sources: Vec<_> = links.into_iter().filter_map(|s| self.resolve(s)).collect();
        json!({"owner":p.versions.first().map(|v|v.author),"versions":versions,"comments":comments,"sources":sources})
    }

    fn project(
        &self,
        actor: Option<u32>,
        id: Option<i64>,
        source: Option<Source>,
        before: Option<i64>,
    ) -> Value {
        let wiki = &self.w.wiki;
        let people: Vec<_> = self
            .w
            .residents
            .values()
            .filter(|r| active(self.w, r.id, self.at))
            .map(|r| json!({"id":r.id,"name":r.name}))
            .collect();
        let pages: Vec<_> = wiki
            .articles
            .keys()
            .rev()
            .filter_map(|n| {
                let p = self.article(*n)?;
                let head = p.head();
                Some(json!({"owner":p.versions[0].author,"target":head.target,"title":head.title,"seq":head.seq}))
            })
            .collect();
        let page = id.and_then(|n| self.article(n)).map(|p| self.detail(p));
        let dispatches: Vec<_> = wiki
            .dispatches
            .keys()
            .rev()
            .filter(|&&n| n < before.unwrap_or(MAX_ID))
            .filter_map(|&n| self.resolve(Source::local(Kind::Dispatch, n)))
            .take(32)
            .collect();
        let posts: Vec<_> = self
            .w
            .posts
            .iter()
            .rev()
            .take(48)
            .filter_map(|p| self.resolve(Source::local(Kind::Post, i64::from(p.id))))
            .take(12)
            .collect();
        let mut snapshot = json!({
            "world_id":self.world_id, "revision":self.w.journal_revision,
            "now_minute":self.at.0, "date":self.at.date_string(), "service_key":"wikipedia", "actor":actor,
            "people":people, "pages":pages,"page":page,"dispatches":dispatches,"posts":posts,
            "source":source.and_then(|s| self.resolve(s)),
        });
        if let Some(a) = actor {
            let note = wiki.notes.get(&a);
            let known:Vec<_>=note.into_iter().flat_map(|n|n.sources.iter().rev())
                .filter_map(|(&seq,&s)| {
                    let source=self.resolve(s)?;
                    Some(json!({"seq":seq,"source":source.source,"root":source.root,"author":source.author,
                        "snippet":source.text.chars().take(84).collect::<String>()}))
                }).collect();
            let read: Vec<_> = note
                .into_iter()
                .flat_map(|n| n.read.values())
                .filter(|i| {
                    self.article(i.target.id)
                        .and_then(|p| p.version(i.target.version))
                        .is_some_and(|v| self.visible(v))
                })
                .collect();
            snapshot["notebook"] = json!({"known":known,"read":read});
        }
        snapshot
    }
}

impl Sim {
    pub fn wiki_cursor(&self) -> Result<(i64, i64)> {
        check_snapshot(&self.world, self.store.wiki_connection()?)?;
        Ok((self.world.journal_revision, self.world.now.0))
    }

    pub fn wiki_view(
        &self,
        access: Access<'_>,
        id: Option<i64>,
        source: Option<Source>,
        before: Option<i64>,
    ) -> Result<Value> {
        let w = &self.world;
        let (world_id, actor) = match access {
            Access::God { world_id, actor } if active(w, actor, w.now) => (world_id, Some(actor)),
            Access::Observe(id) => (id, None),
            _ => anyhow::bail!("wiki: unavailable"),
        };
        ensure!(token(world_id), "wiki: invalid world");
        let conn = self.store.wiki_connection()?;
        check_snapshot(w, conn)?;
        let view = Lookup {
            world_id,
            w,
            at: w.now,
        }
        .project(actor, id, source, before);
        check_snapshot(w, conn)?;
        Ok(view)
    }
}
