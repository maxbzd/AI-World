use super::*;
use serde_json::{Value, json};

const PAGE: usize = 16;

fn audience(visible: &[(i64, &Release)], song: &Release) -> Value {
    let mut all = BTreeSet::new();
    let mut by_site: [BTreeSet<ResidentId>; 3] = Default::default();
    let mut completions = 0;
    for (_, r) in visible
        .iter()
        .filter(|(_, r)| r.artist == song.artist && r.song == song.song)
    {
        let site = match r.service {
            Service::Spotify => 0,
            Service::AppleMusic => 1,
            Service::Soundcloud => 2,
        };
        by_site[site].extend(&r.listeners);
        all.extend(r.listeners.iter().copied());
        completions += r.completions;
    }
    let [s, a, c] = by_site;
    json!({
        "unique":all.len(),
        "spotify":s.len(),"apple_music":a.len(),"soundcloud":c.len(),
        "spotify_apple":s.intersection(&a).count(),
        "spotify_soundcloud":s.intersection(&c).count(),
        "apple_soundcloud":a.intersection(&c).count(),
        "all_three":s.intersection(&a).filter(|id|c.contains(*id)).count(),
        "completions":completions,
    })
}

pub(super) fn project(
    w: &World,
    world_id: &str,
    actor: Option<ResidentId>,
    service: Service,
    artist: Option<ResidentId>,
    page: usize,
) -> Value {
    let m = &w.music;
    let now = w.now;
    let visible: Vec<_> = m
        .releases
        .iter()
        .filter(|(_, r)| r.visible(w, now))
        .map(|(&id, r)| (id, r))
        .collect();
    let offset = page.saturating_mul(PAGE);
    let ids: BTreeSet<_> = visible
        .iter()
        .filter(|(_, r)| r.service == service && artist.is_none_or(|a| a == r.artist))
        .map(|(id, _)| *id)
        .collect();
    let mut curators = BTreeMap::<i64, BTreeSet<ResidentId>>::new();
    let mut lists = Vec::new();
    let mut list_count = 0;
    for (&id, p) in m
        .lists
        .iter()
        .rev()
        .filter(|(_, p)| p.visible(w, now, actor))
    {
        let releases: Vec<_> = p
            .releases
            .iter()
            .filter(|id| ids.contains(id))
            .copied()
            .collect();
        if releases.is_empty() {
            continue;
        }
        if p.public {
            for release in &releases {
                if p.owner != m.releases[release].artist {
                    curators.entry(*release).or_default().insert(p.owner);
                }
            }
        }
        if list_count >= offset && lists.len() < PAGE {
            lists.push(json!({"id":id,"title":p.title,"curator":p.owner,"releases":releases,"public":p.public}));
        }
        list_count += 1;
    }
    let mut tracks: Vec<_> = visible
        .iter()
        .filter(|(_, r)| r.service == service && artist.is_none_or(|a| a == r.artist))
        .copied()
        .collect();
    // Three deterministic policies, no external followers or boosts by name.
    let heard: BTreeSet<_> = tracks
        .iter()
        .filter(|(_, r)| actor.is_some_and(|id| r.listeners.contains(&id)))
        .map(|(_, r)| r.artist)
        .collect();
    tracks.sort_by_key(|(id, r)| {
        let played = actor.is_some_and(|id| r.listeners.contains(&id));
        let rank = match service {
            Service::Spotify => -(curators.get(id).map_or(0, |s| s.len()) as i64),
            Service::AppleMusic => {
                -2 * (r.album.is_some() as i64) - (heard.contains(&r.artist) as i64)
            }
            Service::Soundcloud => r.listeners.len() as i64,
        };
        (Some(r.artist) == actor, played, rank, -*id)
    });
    let cards: Vec<_> = tracks
        .iter()
        .skip(offset)
        .take(PAGE)
        .map(|(id, r)| {
            let song = work(w, r.artist, r.song, "song", now).expect("visible song");
            let album = r
                .album
                .and_then(|a| work(w, r.artist, a, "album", now))
                .map(|a| json!({"id":a.id,"title":a.title}));
            let mut card = json!({
                "release":id,"artist":r.artist,"artist_name":w.residents[&r.artist].name,
                "song":r.song,"title":song.title,"album":album,"released_minute":r.minute,
                "media":"description_only","service_listeners":r.listeners.len(),
                "service_completions":r.completions,
                "visible_releases":audience(&visible,r),
                "distinct_curators":curators.get(id).map_or(0,|s|s.len()),
            });
            if actor == Some(r.artist) {
                card["author_minor"] = json!(r.author_minor);
            }
            card
        })
        .collect();
    let mut data = json!({
        "simulation":"AI World · вымышленный мир, без настоящего аудио",
        "service_key":service,"name":service.name(),"world_id":world_id,
        "revision":w.journal_revision,"now_minute":now.0,"page":page,
        "next_tracks":tracks.len()>offset.saturating_add(PAGE),
        "next_lists":list_count>offset.saturating_add(PAGE),
        "recommendation":match service{
            Service::Spotify=>"Сначала в открытых подборках разных кураторов",
            Service::AppleMusic=>"Сначала из альбомов и знакомые исполнители",
            Service::Soundcloud=>"Сначала малоизвестные записи",
        },
        "price_minor":PRICE_MINOR,"currency":"UAH","minutes":TRACK_MINUTES,
        "direct_author_minor":PRICE_MINOR,"independent_curator_minor":1,
        "releases":cards,"playlists":lists
    });
    if let Some(id) = actor {
        let own = w.residents[&id]
            .works
            .iter()
            .filter(|v| {
                matches!(v.kind.as_str(), "song" | "album") && v.published.is_some_and(|p| p <= now)
            })
            .skip(offset)
            .take(PAGE)
            .map(|v| json!({"id":v.id,"kind":v.kind,"title":v.title}))
            .collect::<Vec<_>>();
        let held = m
            .pending
            .get(&id)
            .filter(|s| s.minute.div_euclid(MIN_PER_DAY) == now.0.div_euclid(MIN_PER_DAY))
            .map_or(0, |s| s.until - s.minute);
        data["player"] = json!({"actor":id,"works":own,"reserved_minutes":held,"remaining_minutes":m.remaining(id,now)-held,
            "pending":m.pending.get(&id).map(|s|json!({"start":s.start,"until_minute":s.until}))});
    }
    data
}
