//! Copy only into the isolated, patched #81 checkout (see README).
use a::{Command, Viewer};
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    social::{accounts as a, reactions as r},
};
use r::{Kind::*, Target};
use serde_json::json;
use std::{
    path::Path,
    sync::{Arc, Barrier},
};
fn pack() -> Pack {
    Pack::load(Path::new("data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn enabled(mut s: Sim) -> Sim {
    s.configure_social(Some("world83")).unwrap();
    s.reactions83 = true;
    s
}
fn reopen(p: &Path) -> Sim {
    enabled(Sim::open_saved(p, pack(), brain()).unwrap())
}
fn rev(s: &Sim) -> u64 {
    s.world.social_view(Viewer::Observer).unwrap().revision()
}
fn principal(a: u64) -> u32 {
    (a % 10) as u32
}
fn owner(a: u64) -> Viewer {
    Viewer::As {
        resident: principal(a),
        account: a,
    }
}
fn account(s: &mut Sim, actor: u64, target: u64, command: Command) {
    let create = matches!(command, Command::CreateAccount { .. });
    let target_kind = if matches!(command, Command::Publish { .. }) {
        a::Target::Post
    } else {
        a::Target::Account
    };
    let req = a::Request {
        world_id: "world83".into(),
        request_id: format!("a:{}", rev(s)),
        expected_revision: rev(s),
        actor_account_id: (!create).then_some(actor),
        target_kind,
        target_id: target,
        command,
    };
    let q = s.social_change(principal(actor), req).unwrap();
    assert!(q.accepted, "{q:?}");
}
fn request(s: &Sim, actor: u64, kind: r::Kind, target: u64, text: Option<&str>) -> r::Request {
    r::Request {
        world_id: "world83".into(),
        request_id: format!("r:{}:{}", actor, rev(s)),
        expected_revision: rev(s),
        actor_account_id: actor,
        kind,
        target_kind: match kind {
            Reply => Target::Comment,
            Delete => Target::Reaction,
            Follow | Unfollow => Target::Account,
            _ => Target::Post,
        },
        target_id: target,
        payload: r::Payload {
            text: text.map(String::from),
            ..Default::default()
        },
    }
}
fn send(s: &mut Sim, r: r::Request) -> r::Receipt {
    s.reaction(principal(r.actor_account_id), r).unwrap()
}
fn act(s: &mut Sim, actor: u64, k: r::Kind, t: u64, text: Option<&str>) -> u64 {
    let r = request(s, actor, k, t, text);
    let q = send(s, r);
    assert!(q.accepted, "{q:?}");
    q.revision
}
fn init(s: &mut Sim, offset: u64) {
    let mut ids = vec![11, 12, 13, 14, 17, 21, 23, 24, 25, 26, 61, 62, 67];
    if offset > 0 {
        ids.reverse()
    }
    for a in ids {
        account(
            s,
            a + offset,
            a + offset,
            Command::CreateAccount {
                app_id: a / 10,
                owner_kind: a::Owner::Resident,
                owner_id: principal(a),
                details: a::Details {
                    handle: format!("user{}", principal(a)),
                    display_name: format!("Житель {}", principal(a)),
                    bio: String::new(),
                    visibility: a::Visibility::Public,
                    disclose_owner: false,
                },
            },
        )
    }
    for x in [12, 13, 14, 23, 24, 25, 26] {
        act(s, x + offset, Follow, x / 10 * 10 + 1 + offset, None);
    }
    let audience = s
        .world
        .social_view(owner(11 + offset))
        .unwrap()
        .audience(&[11 + offset, 21 + offset])
        .unwrap();
    assert_eq!((audience.links, audience.unique_known), (7, 5));
    for (author, vis, text) in [
        (
            11,
            a::Visibility::Public,
            "Кому удобно репетировать у реки?",
        ),
        (11, a::Visibility::Followers, "SECRET83"),
        (21, a::Visibility::Public, "Где найти зал?"),
        (61, a::Visibility::Public, "Репетиция в воскресенье"),
    ] {
        account(
            s,
            author + offset,
            s.world.next_post_id().into(),
            Command::Publish {
                format: a::Format::ShortText,
                visibility: vis,
                text: text.into(),
            },
        );
    }
}
fn contract(p: &Path, mut s: Sim, d: u64) {
    let mut first = request(&s, 13 + d, Like, 1, None);
    let ok = send(&mut s, first.clone());
    assert!(ok.accepted);
    assert_eq!(send(&mut s, first.clone()), ok);
    first.target_id = 2;
    assert_eq!(send(&mut s, first).reason, Some("request_conflict"));
    let again = request(&s, 13 + d, Like, 1, None);
    assert_eq!(send(&mut s, again).reason, Some("already_active"));
    act(&mut s, 13 + d, Unlike, 1, None);
    assert_eq!(
        s.discussion(Viewer::Observer, 1, 0, 10)
            .unwrap()
            .unwrap()
            .counts
            .likes,
        0
    );
    act(&mut s, 13 + d, Like, 1, None);
    let parent = act(&mut s, 12 + d, Comment, 1, Some("В среду?"));
    let before = s.discussion(Viewer::Observer, 1, 0, 10).unwrap().unwrap();
    drop(s);
    let mut s = reopen(p);
    assert_eq!(
        before,
        s.discussion(Viewer::Observer, 1, 0, 10).unwrap().unwrap()
    );
    act(&mut s, 14 + d, Reply, parent, Some("Могу после шести."));
    act(&mut s, 12 + d, Delete, parent, None);
    let bad = request(&s, 14 + d, Reply, parent, Some("ещё"));
    assert_eq!(send(&mut s, bad).reason, Some("unavailable"));
    assert!(
        s.discussion(Viewer::Observer, 1, 0, 10)
            .unwrap()
            .unwrap()
            .comments[0]
            .parent_missing
    );
    let private_before = s.discussion(Viewer::Observer, 1, 0, 10).unwrap().unwrap();
    act(&mut s, 12 + d, Save, 1, None);
    for id in [1, 2] {
        let mut q = request(&s, 12 + d, Share, id, None);
        q.payload.recipient_account_id = Some(17 + d);
        assert!(send(&mut s, q).accepted)
    }
    assert_eq!(
        s.discussion(Viewer::Observer, 1, 0, 10).unwrap().unwrap(),
        private_before
    );
    let links = s.personal_links(owner(17 + d), 0, 10).unwrap().unwrap();
    assert_eq!(links.items.len(), 1);
    assert_eq!(links.items[0].target_id, 1);
    assert!(s.discussion(owner(17 + d), 2, 0, 10).unwrap().is_none());
    assert!(s.personal_links(Viewer::Observer, 0, 10).unwrap().is_none());
    let private = act(&mut s, 14 + d, Comment, 2, Some("PRIVATE83"));
    assert!(s.discussion(owner(12 + d), 2, 0, 10).unwrap().is_some());
    account(&mut s, 11 + d, 12 + d, Command::Revoke {});
    assert!(s.discussion(owner(12 + d), 2, 0, 10).unwrap().is_none());
    act(&mut s, 14 + d, Delete, private, None);
    let mut tele = request(&s, 62 + d, Share, 4, None);
    tele.payload.recipient_account_id = Some(67 + d);
    assert!(send(&mut s, tele).accepted);
    assert_eq!(
        s.personal_links(owner(67 + d), 0, 10)
            .unwrap()
            .unwrap()
            .items
            .len(),
        1
    );
    account(&mut s, 61 + d, 67 + d, Command::Block {});
    assert!(
        s.personal_links(owner(67 + d), 0, 10)
            .unwrap()
            .unwrap()
            .items
            .is_empty()
    );
    let quote = act(&mut s, 13 + d, Quote, 1, Some("Попробуем на набережной"));
    act(&mut s, 14 + d, Comment, 5, Some("У моста"));
    let mut copy = request(&s, 23 + d, Copy, 1, Some("Кто на репетицию?"));
    copy.payload.source_account_id = Some(13 + d);
    assert!(send(&mut s, copy).accepted);
    act(&mut s, 24 + d, Comment, 6, Some("Я буду"));
    assert_eq!(
        s.discussion(Viewer::Observer, 1, 0, 10)
            .unwrap()
            .unwrap()
            .counts,
        r::Counts {
            likes: 1,
            comments: 1,
            quotes: 1,
            copies: 1,
            reposts: 0
        }
    );
    assert_eq!(
        s.discussion(Viewer::Observer, 5, 0, 10)
            .unwrap()
            .unwrap()
            .post
            .origin_post_id,
        Some(1)
    );
    assert_eq!(
        s.discussion(Viewer::Observer, 6, 0, 10)
            .unwrap()
            .unwrap()
            .account
            .app_id,
        2
    );
    let stale = reopen(p);
    account(&mut s, 11 + d, 14 + d, Command::Block {});
    assert!(stale.discussion(owner(14 + d), 1, 0, 10).is_err());
    drop(stale);
    assert!(s.discussion(owner(14 + d), 1, 0, 10).unwrap().is_none());
    act(&mut s, 13 + d, Delete, quote, None);
    assert!(s.discussion(Viewer::Observer, 5, 0, 10).unwrap().is_none());
    let view = s.discussion(Viewer::Observer, 1, 0, 10).unwrap().unwrap();
    let snapshot = s.world.digest();
    s.world.audit_social().unwrap();
    let last = rev(&s);
    drop(s);
    let s = reopen(p);
    assert_eq!(
        view,
        s.discussion(Viewer::Observer, 1, 0, 10).unwrap().unwrap()
    );
    assert_eq!(snapshot, s.world.digest());
    drop(s);

    // Force two independent SQLite writers to race with the same revision.
    let barrier = Arc::new(Barrier::new(2));
    let mut results = vec![];
    std::thread::scope(|scope| {
        let mut handles = vec![];
        for who in [23 + d, 24 + d] {
            let b = barrier.clone();
            handles.push(scope.spawn(move || {
                let mut copy = reopen(p);
                let req = request(&copy, who, Like, 3, None);
                b.wait();
                (who, send(&mut copy, req))
            }));
        }
        for h in handles {
            results.push(h.join().unwrap())
        }
    });
    assert_eq!(results.iter().filter(|(_, q)| q.accepted).count(), 1);
    let mut s = reopen(p);
    assert_eq!(rev(&s), last + 1);
    let loser = results.iter().find(|(_, r)| !r.accepted).unwrap();
    assert_eq!(loser.1.reason, Some("stale_revision"));
    act(&mut s, loser.0, Like, 3, None);
    assert_eq!(
        s.discussion(Viewer::Observer, 3, 0, 10)
            .unwrap()
            .unwrap()
            .counts
            .likes,
        2
    );
    println!(
        "{}",
        json!({"contract":"ok","revision":rev(&s),"links":7,"readers":5,"lost_response":ok.event_ids,"receipt_race":[1,1],"likes_after_retry":2,"public":view.counts})
    );
}
fn main() {
    let args: Vec<_> = std::env::args().collect();
    let p = Path::new(&args[1]);
    let mode = &args[2];
    if mode == "corrupt" {
        assert!(Sim::open_saved(p, pack(), brain()).is_err());
        assert!(Sim::open(p, pack(), brain()).is_err());
        return;
    }
    if mode == "old" {
        let mut s = Sim::open_saved(p, pack(), brain()).unwrap();
        let digest = s.world.digest();
        s.configure_social(Some("world83")).unwrap();
        let q = request(&s, 13, Like, 1, None);
        assert_eq!(send(&mut s, q).reason, Some("off"));
        s.reactions83 = true;
        let post = s
            .world
            .posts
            .iter()
            .find(|p| p.at <= s.world.now)
            .expect("R6 post");
        let archive = s
            .discussion(Viewer::Observer, post.id, 0, 10)
            .unwrap()
            .unwrap();
        assert_eq!(archive.account.service_key, "r6_history");
        assert_eq!(archive.post.estimated_likes, Some(post.likes));
        assert_eq!(archive.post.estimated_comments, Some(post.comments));
        assert_eq!(archive.counts, r::Counts::default());
        s.configure_social(None).unwrap();
        assert_eq!(digest, s.world.digest());
        return;
    }
    let seed = args[3].parse().unwrap();
    let n = args[4].parse().unwrap();
    let days = args[5].parse().unwrap();
    let d = if seed == 83001 { 0 } else { seed * 10 };
    let mut s = enabled(Sim::create(p, pack(), seed, n, brain()).unwrap());
    init(&mut s, d);
    if mode == "contract" {
        return contract(p, s, d);
    }
    let end = s.world.now.plus_days(days);
    if mode == "split" {
        s.run_until(s.world.now.plus_days(3)).unwrap();
        drop(s);
        s = reopen(p);
    }
    if mode == "control" {
        s.reactions83 = false;
    }
    s.run_until(end).unwrap();
    let digest = s.world.digest();
    drop(s);
    let s = reopen(p);
    assert_eq!(digest, s.world.digest());
    let mut decisions = vec![];
    let mut minutes = 0;
    let mut meetings = 0;
    for (idx, (t, ev)) in s.store.load_events().unwrap().iter().enumerate() {
        if let Event::ActionResolved { id, actions, .. } = ev {
            for q in actions {
                if q.ok && matches!(q.primitive, aiworld_core::model::Primitive::Meet { .. }) {
                    meetings += 1
                }
                if let Some(r) = &q.reaction83 {
                    assert_eq!(r.event_id, idx as u64 + 1);
                    assert!(q.ok);
                    assert_eq!(q.minutes, 15);
                    assert_eq!(q.cash_delta_for(*id), 0);
                    minutes += q.minutes;
                    decisions.push(json!({"seq":r.event_id,"at":t.0,"actor":r.request.actor_account_id,"kind":r.request.kind,"post":r.post_id,"minutes":q.minutes}));
                }
            }
        }
    }
    assert_eq!(decisions.is_empty(), mode == "control");
    let n_likes: usize = (1..=4)
        .map(|id| {
            s.discussion(owner(11 + d), id, 0, 10)
                .unwrap()
                .unwrap()
                .counts
                .likes
        })
        .sum();
    assert_eq!(decisions.len(), n_likes);
    println!(
        "{}",
        json!({"seed":seed,"mode":mode,"digest":format!("{digest:016x}"),"revision":rev(&s),"decisions":decisions,"minutes":minutes,"meet_ok":meetings})
    );
}
