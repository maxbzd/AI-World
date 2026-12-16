//! Small synthetic authorities for the browser lab only. The adapter
//! exercising real #81 and the scheduler is separately tested in social83.rs.
use serde_json::{Value, json};
use social83::{Kind::*, *};
use std::{
    collections::{BTreeMap, BTreeSet},
    time::Instant,
};

const NOW: i64 = 10_000;
const SERVICES: [&str; 9] = [
    "",
    "x",
    "threads",
    "instagram",
    "tiktok",
    "youtube",
    "telegram",
    "discord",
    "r6_history",
];
const NAMES: [&str; 8] = [
    "",
    "Вера Ким",
    "Лука Гнатюк",
    "Ника Орлова",
    "Тим Левин",
    "Лиза Мельник",
    "Марк Гай",
    "Дана Рой",
];
const HANDLES: [&str; 8] = ["", "vera", "luka", "nika", "tim", "liza", "mark", "dana"];
#[derive(Clone)]
struct Book {
    entries: BTreeMap<PostId, Material>,
    next: PostId,
    blocked: BTreeSet<(Id, Id)>,
    followers: BTreeSet<(Id, Id)>,
    room: BTreeSet<Id>,
    organizations: BTreeSet<Id>,
}
impl Default for Book {
    fn default() -> Self {
        let mut entries = BTreeMap::new();
        for (id, author, scope, text) in [
            (
                101,
                11,
                Visibility::Public,
                "В субботу сыграем у воды. Ищем место, где слышно акустику без усилителей.",
            ),
            (102, 11, Visibility::Followers, "Скрытый адрес репетиции"),
            (
                103,
                21,
                Visibility::Public,
                "А если пойдёт дождь? Посоветуйте небольшой зал для квартета.",
            ),
            (
                104,
                61,
                Visibility::Public,
                "Канал «По средам». Вечером слушаем акустический дуэт в старом депо.",
            ),
            (
                105,
                71,
                Visibility::Group,
                "Кто захватит стойку для микрофона?",
            ),
            (
                106,
                81,
                Visibility::Public,
                "Первая открытая репетиция. Архивная запись.",
            ),
            (107, 31, Visibility::Public, "История на сутки"),
            (108, 41, Visibility::Public, "Короткая запись репетиции"),
            (109, 51, Visibility::Public, "Видео о настройке инструмента"),
            (
                110,
                11,
                Visibility::Public,
                "Открытая регистрация. Обсуждаем программу субботней встречи.",
            ),
        ] {
            entries.insert(
                id,
                Material {
                    post_id: id,
                    account_id: author,
                    app_id: author / 10,
                    format: match id {
                        107 => "story",
                        108 => "short_video",
                        109 => "long_video",
                        104 => "channel",
                        _ => "short_text",
                    }
                    .into(),
                    created_minute: if id == 107 { NOW + 1 - 1440 } else { 8100 },
                    visibility: scope,
                    text: text.into(),
                    origin_post_id: None,
                    expires_minute: (id == 107).then_some(NOW + 1),
                    estimated_likes: (id == 106).then_some(91),
                    estimated_comments: (id == 106).then_some(14),
                },
            );
        }
        Book {
            entries,
            next: 111,
            blocked: Default::default(),
            followers: [
                (12, 11),
                (13, 11),
                (14, 11),
                (23, 21),
                (24, 21),
                (25, 21),
                (26, 21),
            ]
            .into(),
            room: [71, 72, 73, 74].into(),
            organizations: BTreeSet::new(),
        }
    }
}
impl Gate for Book {
    fn controls(&self, p: u32, actor: Id) -> bool {
        actor < 80 && actor % 10 == Id::from(p) && self.profile(None, actor).is_some()
    }
    fn personal(&self, account: Id) -> bool {
        !self.organizations.contains(&account)
    }
    fn profile(&self, who: Option<Id>, actor: Id) -> Option<Profile> {
        let app = actor / 10;
        let p = (actor % 10) as usize;
        if app == 0
            || app > 8
            || p == 0
            || p > 7
            || who.is_some_and(|i| {
                self.blocked.contains(&(actor, i)) || self.blocked.contains(&(i, actor))
            })
        {
            return None;
        }
        Some(Profile {
            account_id: actor,
            app_id: app,
            service_key: SERVICES[app as usize].into(),
            display_name: NAMES[p].into(),
            handle: HANDLES[p].into(),
        })
    }
    fn original(&self, who: Option<Id>, id: PostId) -> Option<Material> {
        let p = self.entries.get(&id)?;
        self.profile(who, p.account_id)?;
        let allowed = match p.visibility {
            Visibility::Public => true,
            Visibility::Followers => who
                .is_some_and(|v| v == p.account_id || self.followers.contains(&(v, p.account_id))),
            Visibility::Group => who.is_some_and(|v| self.room.contains(&v)),
            Visibility::Private => who == Some(p.account_id),
        };
        allowed.then(|| p.clone())
    }
    fn next_post_id(&self) -> Option<PostId> {
        Some(self.next)
    }
}
#[derive(Default)]
struct Lab {
    book: Book,
    idx: Index,
    events: Vec<Confirmed>,
}
fn context(revision: Id, principal: u32) -> Context<'static> {
    Context {
        revision,
        world_id: "synthetic-83",
        principal,
        now: NOW,
    }
}
impl Lab {
    fn req(&self, actor: Id, kind: Kind, target_id: Id, text: &str) -> Request {
        let revision = self.events.len() as Id;
        Request {
            world_id: "synthetic-83".into(),
            request_id: format!("r:{revision}"),
            expected_revision: revision,
            actor_account_id: actor,
            kind,
            target_kind: match kind {
                Reply => Target::Comment,
                Delete => Target::Reaction,
                Follow | Unfollow => Target::Account,
                _ => Target::Post,
            },
            target_id,
            payload: Payload {
                text: (!text.is_empty()).then(|| text.into()),
                ..Default::default()
            },
        }
    }
    fn add(&mut self, r: Request) -> Check<Id> {
        let ctx = context(self.events.len() as Id, (r.actor_account_id % 10) as u32);
        let e = self.idx.prepare(&self.book, ctx, &r)?;
        self.idx.apply(&self.book, ctx, &e)?;
        if e.new_post_id.is_some() {
            self.book.next += 1
        }
        let id = e.event_id;
        self.events.push(e);
        Ok(id)
    }
    fn do_it(&mut self, a: Id, k: Kind, t: Id, s: &str) -> Id {
        let r = self.req(a, k, t, s);
        self.add(r).unwrap()
    }
    fn public(&self, id: PostId) -> Thread {
        self.idx.thread(&self.book, None, id, NOW, 0, 17).unwrap()
    }
    fn replay(&self) -> Index {
        let mut idx = Index::default();
        let mut book = Book::default();
        for (n, e) in self.events.iter().enumerate() {
            idx.apply(&book, context(n as Id, e.principal), e).unwrap();
            if e.new_post_id.is_some() {
                book.next += 1
            }
        }
        idx
    }
}
fn long(n: usize) -> Lab {
    let mut l = Lab::default();
    let first = l.do_it(12, Comment, 110, "Можно сыграть дуэтом?");
    for i in 1..n {
        let a = 11 + (i as Id % 7);
        l.do_it(
            a,
            Reply,
            first,
            &format!(
                "Заявка №{} · проверка подгрузки и перехода к первой реплике.",
                i
            ),
        );
    }
    l
}
fn demo() -> Value {
    let mut l = long(513);
    let q = l.do_it(
        12,
        Comment,
        101,
        "Вчера играл у моста. После семи там почти не слышно машин.",
    );
    l.do_it(11, Reply, q, "Подойдёт! С какой стороны лучше зайти?");
    l.do_it(14, Reply, q, "С восточной. Там есть пандус.");
    l.do_it(13, Like, 101, "");
    l.do_it(14, Like, 101, "");
    l.do_it(12, Repost, 101, "");
    l.do_it(
        14,
        Quote,
        101,
        "Собираем квартет на набережной. Я возьму виолончель. Кто с нами?",
    );
    let a = l.do_it(13, Comment, 111, "Приду со скрипкой. К какому часу?");
    let b = l.do_it(14, Reply, a, "К шести. Успеем настроиться до заката.");
    l.do_it(13, Reply, b, "Тогда встречаемся у моста.");
    l.do_it(12, Like, 111, "");
    let mut cp = l.req(
        24,
        Copy,
        101,
        "Ищем площадку у воды. Есть идеи для субботы?",
    );
    cp.payload.source_account_id = Some(14);
    l.add(cp).unwrap();
    l.do_it(23, Comment, 112, "Посмотрите у причала.");
    let c = l.do_it(
        23,
        Comment,
        103,
        "В библиотеке есть музыкальная комната. Мы там играли зимой.",
    );
    l.do_it(24, Reply, c, "Подтверждаю. Только вход со двора.");
    l.do_it(21, Reply, c, "Спасибо! Проверю расписание.");
    let mut f = l.req(62, Share, 104, "");
    f.payload.recipient_account_id = Some(63);
    l.add(f).unwrap();
    l.do_it(63, Save, 104, "");
    let c = l.do_it(72, Comment, 105, "У меня есть складная. Подходит?");
    l.do_it(71, Reply, c, "Да, беру кабель и переходник.");
    l.do_it(74, Like, 105, "");
    let mut routes = BTreeMap::new();
    for id in [101, 103, 104, 105, 106, 110, 111, 112] {
        let who = match id {
            103 | 112 => 23,
            104 => 63,
            105 => 73,
            106 => 13,
            _ => 13,
        };
        let first = l.idx.thread(&l.book, Some(who), id, NOW, 0, 17).unwrap();
        let mut tabs = BTreeMap::new();
        for (name, tab) in [
            ("likes", Tab::Likes),
            ("reposts", Tab::Reposts),
            ("quotes", Tab::Quotes),
            ("copies", Tab::Copies),
        ] {
            tabs.insert(
                name,
                l.idx
                    .page(&l.book, Some(who), id, NOW, tab, 0, 17)
                    .unwrap()
                    .1,
            );
        }
        let mut pages = vec![first];
        while let Some(after) = pages.last().unwrap().next {
            pages.push(
                l.idx
                    .thread(&l.book, Some(who), id, NOW, after, 17)
                    .unwrap(),
            )
        }
        routes.insert(id, json!({"pages":pages,"tabs":tabs}));
    }
    let links = l.idx.private(&l.book, 3, 63, NOW, 0, 10).unwrap().items;
    json!({"routes":routes,"private":links})
}

fn measure(n: usize) {
    let l = long(n);
    let first = l.public(110);
    let start = Instant::now();
    for _ in 0..20 {
        let idx = l.replay();
        assert_eq!(idx.thread(&l.book, None, 110, NOW, 0, 17).unwrap(), first);
    }
    let b = start.elapsed().as_micros();
    let start = Instant::now();
    for _ in 0..20 {
        assert_eq!(l.public(110), first)
    }
    let c = start.elapsed().as_micros();
    let mut cursor = 0;
    let mut ids = vec![];
    let mut peak = 0;
    let mut n_pages = 0;
    loop {
        let t = l.idx.thread(&l.book, None, 110, NOW, cursor, 17).unwrap();
        n_pages += 1;
        peak = peak.max(serde_json::to_vec(&t).unwrap().len());
        assert_eq!(t.counts.comments, n);
        ids.extend(t.comments.iter().map(|x| x.event_id));
        match t.next {
            Some(id) => cursor = id,
            None => break,
        }
    }
    assert_eq!(ids, (1..=n as Id).collect::<Vec<_>>());
    println!(
        "{}",
        json!({"total":n,"page":17,"pages":n_pages,"peak_bytes":peak,"B_replay_us_20":b,"C_index_us_20":c,"different":0})
    );
}
fn main() {
    match std::env::args().nth(1).as_deref() {
        Some("measure") => {
            measure(100);
            measure(513);
            measure(2000)
        }
        _ => println!("{}", demo()),
    }
}
#[cfg(test)]
mod tests;
