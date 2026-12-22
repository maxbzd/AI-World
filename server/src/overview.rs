//! Read-only supplement to /api/news. Never serialize the registry or private steps.
use aiworld_core::initiatives::{Card, Stage};
use aiworld_core::time::SimTime;
use serde_json::{Value, json};

const MAX_PUBLICATIONS: usize = 100;

fn publications<'a>(cards: impl Iterator<Item = &'a Card>, now: SimTime) -> Vec<Value> {
    let mut public: Vec<_> = cards
        .filter(|c| c.stage == Stage::Published && c.created <= c.updated && c.updated <= now)
        .collect();
    public.sort_unstable_by_key(|c| std::cmp::Reverse((c.updated, c.id)));
    public.truncate(MAX_PUBLICATIONS);
    public
        .into_iter()
        .map(|c| {
            // In the registry, adoption increments users without moving updated.
            // fee_uah is the use price, NOT a production cost or actual revenue.
            json!({
                "id": c.id, "title": c.title, "need": c.need,
                "owner": c.owner, "partner": c.partner,
                "created": c.created.date_string(), "published": c.updated.date_string(),
                "fee_uah": c.fee_uah, "users": c.users,
            })
        })
        .collect()
}

pub(super) fn read(world: &aiworld_core::world::World, world_id: Option<&str>) -> Value {
    json!({
        "world_id": world_id,
        "seed": world.seed.to_string(),
        "publications": publications(world.initiatives.items.values().map(|i| &i.card), world.now),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use aiworld_core::initiatives::Track;

    fn card(id: u32, stage: Stage) -> Card {
        Card {
            id,
            stage,
            title: "Карта".into(),
            need: "Найти парк".into(),
            owner: 7,
            partner: Some(2),
            invite: Some(99),
            parent: None,
            method: "не для ленты".into(),
            field: "art".into(),
            track: Track::Venture,
            created: SimTime(10),
            updated: SimTime(1440),
            owner_work: true,
            partner_work: true,
            attempts: 4,
            fee_uah: 25,
            users: 3,
        }
    }

    #[test]
    fn only_published_and_already_visible() {
        let mut cards = [
            Stage::Draft, Stage::Prototype, Stage::Testing,
            Stage::Ready, Stage::Stopped, Stage::Published,
        ]
        .map(|stage| card(1, stage));
        assert!(publications(cards.iter(), SimTime(1439)).is_empty());
        let found = publications(cards.iter(), SimTime(1440));
        assert_eq!(found.len(), 1);
        assert_eq!(found[0], json!({
            "id": 1, "owner": 7, "partner": 2, "title": "Карта", "need": "Найти парк",
            "fee_uah": 25, "users": 3, "created": SimTime(10).date_string(),
            "published": SimTime(1440).date_string(),
        }));
        cards[5].created = SimTime(1500);
        assert!(publications(cards.iter(), SimTime(2000)).is_empty());
    }

    #[test]
    fn bounded_latest_first_with_stable_ties() {
        let mut cards: Vec<_> = (1..=105).map(|id| card(id, Stage::Published)).collect();
        cards[0].updated = SimTime(1450);
        let found = publications(cards.iter(), SimTime(1500));
        assert_eq!(found.len(), MAX_PUBLICATIONS);
        assert_eq!(found[0]["id"], 1);
        assert_eq!(found[1]["id"], 105);
        assert_eq!(found.last().unwrap()["id"], 7);
    }
}
