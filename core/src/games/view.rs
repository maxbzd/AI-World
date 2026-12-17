use super::*;
use crate::sim::Sim;
use anyhow::{Result, ensure};
use serde_json::{Value, json};

/// A temporary integration host can re-resolve a handbook (#105) or club
/// (#85) on every read. Never persist copied names, images, notes or grants.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct Reference<'a> {
    pub world_id: &'a str,
    pub work: u32,
    pub author: Rid,
    pub version: u32,
}

impl Page {
    fn card(&self, w: &World, actor: Option<Rid>) -> Option<Value> {
        let author = eligible(w, self.author, w.now)?;
        let art = author
            .works
            .iter()
            .find(|x| x.id == self.work && x.kind == "game")?;
        if self.withdrawn {
            return None;
        }
        let active = |s: &&Session| s.at > w.now.0 - MIN_PER_WEEK && s.at <= w.now.0;
        let rating = |all: bool| {
            let v: Vec<_> = self
                .reviews
                .values()
                .filter(|r| all || r.version == self.version)
                .collect();
            json!({"count":v.len(),"positive":v.iter().filter(|r|r.recommend).count()})
        };
        let mut card = json!({
            "id":self.id,"author":self.author,"work":self.work,"title":art.title,
            "version":self.version,"published":self.published,"repair_seq":self.repair,
            "store":{"service_key":"steam","name":"Steam","price_minor":self.price_minor,
                     "currency":"UAH","buyers":self.sold.len(),"active_7d":self.players.values().filter(active).count()},
            "trial":{"service_key":"itch_io","name":"itch.io","minutes":10,
                     "active_7d":self.trials.values().filter(active).count(),"board":self.tutorial},
            "reviews":rating(true),"current_reviews":rating(false),
            "community":self.thread.iter().rev().take(24).collect::<Vec<_>>(),
            "community_total":self.thread.len()
        });
        if let Some(id) = actor {
            let s = self.players.get(&id);
            let buyer = self.sold.contains_key(&id);
            let can_rate = session(self, id, w.now).is_ok();
            let mut me = json!({"wished":self.wishes.contains(&id),"owns":buyer,
                "can_review":can_rate,"can_trial":id!=self.author&&slot(w,&w.residents[&id],w.now,10),
                "can_play":buyer&&slot(w,&w.residents[&id],w.now,30),
                "last_play":s,"last_trial":self.trials.get(&id),"review":self.reviews.get(&id)});
            if buyer || id == self.author {
                me["board"] = json!(self.puzzle);
            }
            if id == self.author && self.jammed.is_some() {
                me["repair_report"] = json!(
                    self.thread
                        .iter()
                        .find(|x| x.version == self.version && x.message == Topic::Jam)
                        .map(|x| x.seq)
                );
            }
            card["me"] = me;
        }
        Some(card)
    }
}
impl Sim {
    pub fn game_page(&self, access: Access<'_>, author: Rid, work: u32) -> Result<Value> {
        self.game_page_with(access, author, work, |_| None)
    }

    /// Trusted integration point. Return only public numeric references to
    /// currently readable resources, never a document or a permission cache.
    pub fn game_page_with(
        &self,
        access: Access<'_>,
        author: Rid,
        work: u32,
        links: impl FnOnce(Reference<'_>) -> Option<(u64, i64)>,
    ) -> Result<Value> {
        let w = &self.world;
        let (id, actor) = match access {
            Access::Disabled => anyhow::bail!("disabled"),
            Access::Observe(id) => (id, None),
            Access::Player { world_id, actor } => {
                ensure!(eligible(w, actor, w.now).is_some(), "unavailable");
                (world_id, Some(actor))
            }
        };
        ensure!(token(id), "invalid world");
        journal::current(self.store.games_connection()?, w)?;
        let mut card = w.games.find(author, work).and_then(|p| p.card(w, actor));
        if let Some(c) = card.as_mut() {
            let v = c["version"].as_u64().unwrap() as u32;
            if let Some((club, manual)) = links(Reference {
                world_id: id,
                author,
                work,
                version: v,
            })
            .filter(|(club, manual)| {
                (1..(1u64 << 53)).contains(club) && (1..(1i64 << 53)).contains(manual)
            }) {
                c["community_app_id"] = json!(club);
                c["manual_seq"] = json!(manual);
            }
        }
        journal::current(self.store.games_connection()?, w)?;
        Ok(
            json!({"world_id":id,"revision":w.journal_revision,"now_minute":w.now.0,
            "simulation":"AI World","page":card}),
        )
    }
}
