use super::*;

#[derive(Debug, Serialize)]
pub struct Card {
    pub link: Link,
    pub channel_owner: u32,
    pub service_name: &'static str,
    pub work_id: u32,
    pub title: String,
    pub chapter: Option<Chapter>,
    pub minutes: i64,
    pub window: Window,
    pub available: bool,
    pub reviews: Vec<(u8, String)>,
    pub review_count: usize,
    /// Not even a null-valued actor-specific field in observer responses.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub position: Option<i64>,
}

#[derive(Debug, Serialize)]
pub struct Catalog {
    pub simulation: bool,
    pub world_id: String,
    pub revision: Id,
    pub now: SimTime,
    pub cards: Vec<Card>,
}

#[derive(Debug, Serialize)]
pub struct Desk {
    pub actor: u32,
    pub cash_minor: i64,
    /// Published R6 films by this author, with current income and enrollment.
    pub works: Vec<(u32, String, i64, Option<Id>)>,
    /// Includes withdrawn windows, so a new permit must name its predecessor.
    pub licenses: Vec<(Link, Option<Window>)>,
    pub pending: Option<(Id, Link, SimTime)>,
    pub own_reviews: Vec<Id>,
    pub catalog: Catalog,
}

impl Catalog {
    pub(super) fn build(s: &Session, actor: Option<u32>) -> Self {
        let w = s.world();
        let now = w.now;
        let mut cards = Vec::new();
        for (&id, movie) in &w.cinema.titles {
            let Ok(work) = command::published(w, movie.author, movie.work_id, now) else {
                continue;
            };
            for (&service, g) in &movie.grants {
                let Some(window) = g.window.as_ref().filter(|r| now < r.until) else {
                    continue;
                };
                let available = now >= window.premiere;
                let link = Link {
                    title_id: id,
                    service,
                    license_seq: g.seq,
                };
                let service_name = match service {
                    Service::Youtube => "YouTube",
                    Service::Netflix => "Netflix",
                    Service::Independent => "Кинотеатр автора",
                };
                // A public review belongs to that exact edition, not to any
                // future relisting. Do not enumerate the identities of viewers.
                let visible = movie.reviews.iter().filter(|(viewer, (_, _, l))| {
                    available && *l == link && command::person(w, **viewer, now).is_ok()
                });
                let review_count = visible.clone().count();
                let reviews = visible
                    .take(20)
                    .map(|(_, (stars, text, _))| (*stars, text.clone()))
                    .collect();
                cards.push(Card {
                    link,
                    channel_owner: movie.author,
                    service_name,
                    work_id: movie.work_id,
                    title: work.title.clone(),
                    chapter: movie.chapter.clone(),
                    minutes: movie.minutes,
                    window: window.clone(),
                    available,
                    reviews,
                    review_count,
                    position: actor.map(|who| movie.at(who)),
                });
            }
        }
        cards.sort_by_key(|v| {
            (
                v.link.service,
                v.channel_owner,
                v.chapter
                    .as_ref()
                    .map(|e| (e.series_id, e.season, e.episode)),
                v.link.title_id,
            )
        });
        Self {
            simulation: true,
            world_id: s.id().into(),
            revision: s.revision(),
            now,
            cards,
        }
    }
}

impl Desk {
    pub(super) fn build(s: &Session, who: u32) -> Result<Self> {
        let w = s.world();
        let resident = command::person(w, who, w.now)?;
        let films = &w.cinema.titles;
        let works = resident
            .works
            .iter()
            .filter(|f| f.kind == "film" && f.published.is_some_and(|p| p <= w.now))
            .map(|f| {
                (
                    f.id,
                    f.title.clone(),
                    f.income_minor,
                    films
                        .iter()
                        .find_map(|(id, m)| (m.author == who && m.work_id == f.id).then_some(*id)),
                )
            })
            .collect();
        let licenses = films
            .iter()
            .filter(|(_, m)| m.author == who)
            .flat_map(|(&title_id, m)| {
                m.grants.iter().map(move |(&service, g)| {
                    (
                        Link {
                            title_id,
                            service,
                            license_seq: g.seq,
                        },
                        g.window.clone(),
                    )
                })
            })
            .collect();
        let pending = w.cinema.pending.get(&who).map(|p| (p.seq, p.link, p.end));
        let own_reviews = films
            .iter()
            .filter_map(|(id, m)| m.reviews.contains_key(&who).then_some(*id))
            .collect();
        Ok(Desk {
            actor: who,
            cash_minor: resident.cash_minor,
            works,
            licenses,
            pending,
            own_reviews,
            catalog: Catalog::build(s, Some(who)),
        })
    }
}
