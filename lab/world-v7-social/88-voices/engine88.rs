//! Disposable AI World scenarios; no mutation of an existing player save.
use a::{Command, Viewer, Visibility};
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
    social::{accounts as a, reactions as r, voices as v},
};
use serde_json::{Value, json};
use std::{collections::BTreeSet, path::Path};

const WORLD: &str = "new88";
fn pack() -> Pack {
    Pack::load(Path::new("data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn enable(mut sim: Sim, voices: bool) -> Sim {
    sim.configure_social(Some(WORLD)).unwrap();
    sim.reactions83 = true;
    sim.voices88 = voices;
    sim
}
fn reopen(path: &Path, voices: bool) -> Sim {
    let sim = Sim::open_saved(path, pack(), brain()).unwrap();
    assert!(!sim.reactions83 && !sim.voices88);
    enable(sim, voices)
}
fn revision(sim: &Sim) -> u64 {
    sim.world.social_view(Viewer::Observer).unwrap().revision()
}
fn actor(account: u64) -> u32 {
    (account % 10) as u32
}
fn owner(account: u64) -> Viewer {
    Viewer::As {
        resident: actor(account),
        account,
    }
}
fn account(id: u64) -> v::Account {
    let key = match id / 10 {
        1 => "x",
        2 => "threads",
        3 => "instagram",
        6 => "telegram",
        7 => "discord",
        _ => panic!(),
    };
    v::Account {
        account_id: id,
        app_id: id / 10,
        service: v::Service::from_key(key).unwrap(),
    }
}

fn admin(sim: &mut Sim, account: u64, target: u64, cmd: Command) -> u64 {
    let create = matches!(cmd, Command::CreateAccount { .. });
    let target_kind = if matches!(cmd, Command::Publish { .. }) {
        a::Target::Post
    } else {
        a::Target::Account
    };
    let request = a::Request {
        request_id: format!("fixture:{}", revision(sim)),
        world_id: WORLD.into(),
        expected_revision: revision(sim),
        actor_account_id: (!create).then_some(account),
        target_kind,
        target_id: target,
        command: cmd,
    };
    let receipt = sim.social_change(actor(account), request).unwrap();
    assert!(receipt.accepted, "{receipt:?}");
    receipt.revision
}
fn setup(sim: &mut Sim, ids: &[u64], readers: &[u64]) {
    for &i in ids {
        admin(
            sim,
            i,
            i,
            Command::CreateAccount {
                app_id: i / 10,
                owner_kind: a::Owner::Resident,
                owner_id: actor(i),
                details: a::Details {
                    handle: format!("author_{}", actor(i)),
                    display_name: format!("Персонаж {}", actor(i)),
                    visibility: Visibility::Public,
                    bio: String::new(),
                    disclose_owner: false,
                },
            },
        );
    }
    for &i in readers {
        admin(sim, i, i / 10 * 10 + 1, Command::Follow {});
    }
}
fn post(sim: &mut Sim, id: u64, text: &str, visibility: Visibility) -> u64 {
    let target = sim.world.next_post_id() as u64;
    admin(
        sim,
        id,
        target,
        Command::Publish {
            format: a::Format::ShortText,
            visibility,
            text: text.into(),
        },
    );
    target
}
fn turn<'a>(sim: &Sim, id: u64, key: &'a str) -> v::Turn<'a> {
    v::Turn {
        world_id: WORLD,
        actor: account(id),
        expected_revision: revision(sim),
        at_minute: sim.world.now.0,
        minutes_left: 45,
        request_id: key,
        audience: v::Audience::Public,
        character: v::Character {
            outgoing: 0.7,
            open: 0.86,
            kind: 0.7,
            careful: if id == 14 { 0.8 } else { 0.39 },
            anxious: 0.32,
        },
        recent: &[],
    }
}
fn original<'a>(sim: &'a Sim, id: u64) -> v::Read<'a> {
    let p = sim
        .world
        .social_view(owner(id))
        .unwrap()
        .material(1, 11, 101)
        .unwrap();
    v::Read {
        post_id: p.post_id,
        app_id: p.app_id,
        account_id: p.account_id,
        created_minute: p.created_minute,
        expires_minute: p.expires_minute,
        public: p.visibility == Visibility::Public,
        text: &p.text,
        reader: account(id),
    }
}
fn proposal(sim: &Sim, id: u64, key: &str, o: v::Occasion<'_>) -> r::Request {
    let q =
        v::decide(turn(sim, id, key), o, v::Strategy::Personal).expect("expected synthetic intent");
    serde_json::from_value(serde_json::to_value(q.request).unwrap()).unwrap()
}
fn command(sim: &Sim, id: u64, k: r::Kind, target: u64) -> r::Request {
    r::Request {
        actor_account_id: id,
        world_id: WORLD.into(),
        request_id: format!("admin:{}", revision(sim)),
        kind: k,
        target_kind: r::Target::Post,
        target_id: target,
        expected_revision: revision(sim),
        payload: r::Payload::default(),
    }
}
fn apply(sim: &mut Sim, cmd: r::Request) -> u64 {
    let id = actor(cmd.actor_account_id);
    let receipt = sim.reaction(id, cmd.clone()).unwrap();
    assert!(receipt.accepted, "{receipt:?}");
    assert_eq!(sim.reaction(id, cmd).unwrap(), receipt);
    assert_eq!(receipt.amount_minor, 0);
    receipt.revision
}
fn summary(sim: &Sim) -> (usize, usize) {
    let n = sim
        .world
        .social_view(owner(11))
        .unwrap()
        .audience(&[11, 21])
        .unwrap();
    (n.links, n.unique_known)
}

fn contract(mut sim: Sim, path: &Path) {
    use v::Occasion::*;
    setup(
        &mut sim,
        &[11, 12, 13, 14, 17, 21, 23, 24, 25, 26, 31, 62, 71],
        &[12, 13, 14, 23, 24, 25, 26],
    );
    assert_eq!(summary(&sim), (7, 5));
    // Reserve 1..100 through the real allocator in this isolated contract world only.
    for _ in 0..100 {
        post(&mut sim, 17, "Технический резерв", Visibility::Private);
    }
    let seed = v::Idea {
        topic: v::Topic::Garden,
        from: v::From::Hobby,
        seen_minute: sim.world.now.0,
        public_ok: true,
    };
    let q = v::decide(
        turn(&sim, 11, "author"),
        Publish {
            next_post_id: 101,
            idea: seed,
        },
        v::Strategy::Personal,
    )
    .unwrap();
    let req: a::Request = serde_json::from_value(serde_json::to_value(q.request).unwrap()).unwrap();
    assert!(sim.world.validate_social(1, &req).is_ok());
    let ok = sim.social_change(1, req.clone()).unwrap();
    assert!(ok.accepted);
    assert_eq!(sim.social_change(1, req).unwrap(), ok);
    assert_eq!(
        post(
            &mut sim,
            11,
            "PRIVATE88: где рассада?",
            Visibility::Followers
        ),
        102
    );
    // Other platform, same owner, explicit separate visibility and address.
    for (id, aud, expect) in [
        (31, v::Audience::Peers, true),
        (71, v::Audience::Friends, false),
    ] {
        let t = v::Turn {
            audience: aud,
            ..turn(&sim, id, if id == 31 { "photo" } else { "group" })
        };
        let q = v::decide(
            t,
            Publish {
                next_post_id: sim.world.next_post_id(),
                idea: seed,
            },
            v::Strategy::Personal,
        )
        .unwrap();
        let p: a::Request =
            serde_json::from_value(serde_json::to_value(q.request).unwrap()).unwrap();
        let out = sim.social_change(1, p).unwrap();
        assert_eq!(out.accepted, expect);
        if !expect {
            assert_eq!(out.reason, Some("invalid_material"));
        }
    }
    let like = command(&sim, 13, r::Kind::Like, 101);
    apply(&mut sim, like);
    let repeated = command(&sim, 13, r::Kind::Like, 101);
    assert_eq!(
        sim.reaction(3, repeated).unwrap().reason,
        Some("already_active")
    );
    let cancel = command(&sim, 13, r::Kind::Unlike, 101);
    apply(&mut sim, cancel);
    let comment = proposal(
        &sim,
        12,
        "comment",
        Discuss {
            source: original(&sim, 12),
            parent: None,
            can_help: false,
        },
    );
    let parent = apply(&mut sim, comment);
    let visible = sim.discussion(owner(14), 101, 0, 20).unwrap().unwrap();
    let prior = visible
        .comments
        .iter()
        .find(|x| x.event_id == parent)
        .unwrap();
    let reply = proposal(
        &sim,
        14,
        "reply",
        Discuss {
            source: original(&sim, 14),
            parent: Some(v::Parent {
                event_id: prior.event_id,
                post_id: visible.post.post_id,
                account_id: prior.actor_account_id,
                at_minute: prior.at_minute,
                public: prior.visibility == r::Visibility::Public,
                text: prior.text.as_deref().unwrap(),
            }),
            can_help: false,
        },
    );
    let child = apply(&mut sim, reply);
    let share = proposal(
        &sim,
        12,
        "private",
        Forward {
            source: original(&sim, 12),
            recipient: account(17),
            requested: v::Topic::Garden,
        },
    );
    apply(&mut sim, share);
    let mut forced = command(&sim, 12, r::Kind::Share, 102);
    forced.payload.recipient_account_id = Some(17);
    apply(&mut sim, forced);
    let links = sim.personal_links(owner(17), 0, 20).unwrap().unwrap();
    assert_eq!(links.items.len(), 1);
    assert_eq!(links.items[0].target_id, 101);
    assert!(sim.discussion(owner(17), 102, 0, 20).unwrap().is_none());
    let quote = proposal(&sim, 12, "x", Quote(original(&sim, 12)));
    let new_x = sim.world.next_post_id();
    apply(&mut sim, quote);
    let elsewhere = proposal(&sim, 62, "elsewhere", Elsewhere(original(&sim, 12)));
    let new_tg = sim.world.next_post_id();
    apply(&mut sim, elsewhere);
    let thread = |s: &Sim, i| s.discussion(Viewer::Observer, i, 0, 20).unwrap();
    let x = thread(&sim, new_x).unwrap();
    let tg = thread(&sim, new_tg).unwrap();
    assert_eq!(x.post.origin_post_id, Some(101));
    assert_eq!(tg.post.origin_post_id, Some(101));
    assert_ne!(x.post.text, tg.post.text);
    assert_ne!(x.post.app_id, tg.post.app_id);
    let before = thread(&sim, 101).unwrap();
    assert_eq!(
        (
            before.counts.likes,
            before.counts.comments,
            before.counts.quotes,
            before.counts.copies
        ),
        (0, 2, 1, 1)
    );
    assert_eq!(before.comments[1].parent_id, Some(parent));
    fn map(p: &r::Material, reader: v::Account) -> v::Read<'_> {
        v::Read {
            post_id: p.post_id,
            app_id: p.app_id,
            account_id: p.account_id,
            created_minute: p.created_minute,
            expires_minute: p.expires_minute,
            public: p.visibility == r::Visibility::Public,
            text: &p.text,
            reader,
        }
    }
    let rows = [
        (map(&tg.post, account(62)), tg.post.origin_post_id),
        (map(&x.post, account(12)), x.post.origin_post_id),
        (original(&sim, 12), None),
    ];
    assert_eq!(v::trace(sim.world.now.0, v::Topic::Garden, &rows), (1, 2));
    let saved = revision(&sim);
    drop(sim);
    let mut sim = reopen(path, true);
    assert_eq!(summary(&sim), (7, 5));
    assert_eq!(thread(&sim, 101).unwrap(), before);
    assert_eq!(thread(&sim, new_x).unwrap(), x);
    assert_eq!(thread(&sim, new_tg).unwrap(), tg);
    assert_eq!(revision(&sim), saved);
    let mut stale = proposal(&sim, 12, "stale", Quote(original(&sim, 12)));
    let mut spoof = stale.clone();
    spoof.request_id = "game88:2:0".into();
    assert_eq!(sim.reaction(2, spoof).unwrap().reason, Some("reserved"));
    admin(&mut sim, 11, 12, Command::Block {});
    assert_eq!(
        sim.reaction(2, stale.clone()).unwrap().reason,
        Some("stale_revision")
    );
    stale.expected_revision = revision(&sim);
    assert!(!sim.reaction(2, stale).unwrap().accepted);
    assert!(
        sim.world
            .social_view(owner(12))
            .unwrap()
            .material(1, 11, 102)
            .is_none()
    );
    admin(&mut sim, 11, 11, Command::Close {});
    drop(sim);
    let sim = reopen(path, false);
    for id in [101, 102, new_x, new_tg] {
        assert!(thread(&sim, id).is_none());
    }
    assert!(
        sim.personal_links(owner(17), 0, 10)
            .unwrap()
            .unwrap()
            .items
            .is_empty()
    );
    sim.world.audit_social().unwrap();
    println!(
        "{}",
        json!({"type":"scripted-contract","links":7,"people":5,"likes":0,"parent":parent,
        "reply":child,"opened":[101,new_x,new_tg],"public":before.post.text,
        "x":x.post.text,"telegram":tg.post.text,"revision_after_reopen":saved,
        "private_delivery":false,"discord_group":"invalid_material","after_close_visible":0})
    );
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let path = Path::new(&args[1]);
    let mode = &args[2];
    if mode == "validate" {
        let _ = Sim::open_saved(path, pack(), brain()).unwrap();
        return;
    }
    assert!(!path.exists(), "only a fresh lab file");
    let seed: u64 = args[3].parse().unwrap();
    let mut sim = enable(
        Sim::create(path, pack(), seed, 30, brain()).unwrap(),
        mode != "likes",
    );
    if mode == "contract" {
        return contract(sim, path);
    }
    let case: usize = args[4].parse().unwrap();
    let (app, text) = match case {
        0 => (1, "Думаю, стоит высадить всю рассаду сразу."),
        1 => (
            2,
            "Есть идея: сначала короткая репетиция хора без сопровождения.",
        ),
        2 => (
            6,
            "Предлагаю добавить проверку цепи велосипеда перед выездом.",
        ),
        3 => (1, "Прошу не отвечать. Как защитить рассаду?"),
        4 => (2, "Предлагаю сначала сверить график смен."),
        5 => (6, "Давайте сравним путь на автобусе в разные дни."),
        6 => (1, "Как исправить ошибку в коде?"),
        7 => (1, "Не пишите, это личное. Как выбрать книгу?"),
        _ => panic!(),
    };
    let members: Vec<_> = (1..=7).map(|n| app * 10 + n).collect();
    setup(&mut sim, &members, &members[1..]);
    let root = post(&mut sim, members[0], text, Visibility::Public);
    assert_eq!(root, 1);
    let reads = revision(&sim);
    for _ in 0..8 {
        let _ = sim.discussion(Viewer::Observer, 1, 0, 8).unwrap().unwrap();
    }
    assert_eq!(reads, revision(&sim));
    if mode == "quiet" {
        sim.reactions83 = false;
    }
    let finish = sim.world.now.plus_days(14);
    if mode == "split" {
        sim.run_until(sim.world.now.plus_days(3)).unwrap();
        drop(sim);
        sim = reopen(path, true)
    }
    sim.run_until(finish).unwrap();
    let digest = sim.world.digest();
    if mode == "quiet" {
        assert!(
            sim.discussion(Viewer::Observer, 1, 0, 20)
                .unwrap()
                .is_none()
        );
        sim.reactions83 = true; // turn on the projection only after the trial
        assert_eq!(sim.world.digest(), digest);
    }
    let thread = sim.discussion(Viewer::Observer, 1, 0, 20).unwrap().unwrap();
    drop(sim);
    let sim = reopen(path, false);
    assert_eq!(sim.world.digest(), digest);
    assert_eq!(
        sim.discussion(Viewer::Observer, 1, 0, 20).unwrap().unwrap(),
        thread
    );
    let mut authors = BTreeSet::new();
    let mut last = -1;
    let mut distinct = BTreeSet::new();
    let mut chain = vec![];
    let (mut meets, mut sleep, mut posts, mut cost) = (0, 0, 0, 0);
    let mut originals = BTreeSet::new();
    for (index, (t, event)) in sim.store.load_events().unwrap().iter().enumerate() {
        if let Event::ActionResolved { id, actions, .. } = event {
            for a in actions.iter().filter(|a| a.ok) {
                if matches!(a.primitive, Primitive::Meet { .. }) {
                    meets += 1;
                }
                if matches!(
                    a.primitive,
                    Primitive::SpendTime {
                        activity: aiworld_core::model::Activity::Sleep
                            | aiworld_core::model::Activity::Relax,
                        ..
                    }
                ) {
                    sleep += a.minutes;
                }
                for (_, effect) in &a.effects {
                    if let Delta::Post { text, .. } = effect {
                        posts += 1;
                        originals.insert(text.clone());
                    }
                }
                if let Some(r) = &a.reaction83 {
                    if r.request.request_id.starts_with("game88:") {
                        assert!(
                            r.at_minute >= last,
                            "a later scheduled reflection cannot see a future reply"
                        );
                        last = r.at_minute;
                    }
                    assert_eq!(r.post_id, 1);
                    assert_eq!(r.event_id, index as u64 + 1);
                    assert_eq!(r.at_minute, t.0);
                    assert_eq!(r.principal, *id);
                    assert!(authors.insert(*id));
                    assert_eq!(a.cash_delta_for(*id), 0);
                    assert_eq!(a.minutes, 15);
                    cost += a.minutes;
                    if let Some(line) = &r.request.payload.text {
                        assert!(distinct.insert(line.clone()));
                        assert!(
                            thread
                                .comments
                                .iter()
                                .any(|c| c.event_id == r.event_id && c.text.as_ref() == Some(line))
                        );
                    }
                    chain.push(json!({"seq":r.event_id,"minute":r.at_minute,"actor":r.request.actor_account_id,
                        "resident":id,"cost":a.minutes,"kind":r.request.kind,"text":r.request.payload.text}));
                }
            }
        }
    }
    assert_eq!(chain.len(), thread.counts.comments + thread.counts.likes);
    if mode == "quiet" || matches!(case, 3 | 7) && mode != "likes" {
        assert!(chain.is_empty());
    }
    let out: Value = json!({"seed":seed,"mode":mode,"case":case,"revision":revision(&sim),"digest":format!("{digest:016x}"),
        "service":account(members[0]).service.key(),"seed_author":members[0],"seed_text":text,
        "automatic":chain,"minutes":cost,"meet_ok":meets,"rest_minutes":sleep,
        "classic_posts":posts,"classic_repeated":posts-originals.len()});
    println!("{out}");
}
