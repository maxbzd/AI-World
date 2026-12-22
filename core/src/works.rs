//! Creative works: books, songs, films, games. A work takes months, comes out with a quality
//! drawn from the author, and then earns for a while. Incomes are estimates, not market data.

pub struct Kind {
    pub id: &'static str,
    pub ru: &'static str,
    pub months: u32,
    /// Monthly takings of an average work of quality 50 right after release, base-year UAH.
    pub income_uah: f64,
    /// Share of the income left a month later.
    pub decay: f64,
}

pub const KINDS: [Kind; 8] = [
    Kind { id: "poem", ru: "стихи", months: 1, income_uah: 150.0, decay: 0.8 },
    Kind { id: "song", ru: "песня", months: 1, income_uah: 600.0, decay: 0.85 },
    Kind { id: "painting", ru: "картина", months: 1, income_uah: 1500.0, decay: 0.7 },
    Kind { id: "album", ru: "альбом", months: 4, income_uah: 2500.0, decay: 0.9 },
    Kind { id: "book", ru: "книга", months: 6, income_uah: 3500.0, decay: 0.93 },
    Kind { id: "app", ru: "приложение", months: 6, income_uah: 5000.0, decay: 0.94 },
    Kind { id: "game", ru: "игра", months: 9, income_uah: 7000.0, decay: 0.92 },
    Kind { id: "film", ru: "фильм", months: 8, income_uah: 8000.0, decay: 0.88 },
];

pub fn kind(id: &str) -> Option<&'static Kind> {
    let id = id.trim().to_lowercase();
    KINDS.iter().find(|k| k.id == id).or_else(|| match id.as_str() {
        "novel" | "story" | "ebook" | "article" | "blog" => KINDS.iter().find(|k| k.id == "book"),
        "music" | "track" | "single" => KINDS.iter().find(|k| k.id == "song"),
        "art" | "drawing" | "sculpture" | "illustration" => KINDS.iter().find(|k| k.id == "painting"),
        "software" | "program" | "website" | "saas" => KINDS.iter().find(|k| k.id == "app"),
        "video_game" | "videogame" => KINDS.iter().find(|k| k.id == "game"),
        "movie" | "short_film" | "documentary" | "video" => KINDS.iter().find(|k| k.id == "film"),
        _ => None,
    })
}

pub fn ru(id: &str) -> &'static str {
    KINDS.iter().find(|k| k.id == id).map(|k| k.ru).unwrap_or("произведение")
}
