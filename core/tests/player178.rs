use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Tier,
    pack::Pack,
    sim::{Sim, player::Action},
};
use serde_json::Value;
use std::path::{Path, PathBuf};
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Fixture(PathBuf);
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn world(seed: u64, tag: &str) -> (Fixture, PathBuf, Sim) {
    let dir = std::env::temp_dir().join(format!("player178-{}-{tag}-{seed}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let db = dir.join("world.db");
    let s = Sim::create(&db, pack(), seed, 12, brain()).unwrap();
    (Fixture(dir), db, s)
}
fn submit(s: &mut Sim, key: &str, a: Action) -> anyhow::Result<Value> {
    let v = s.player_view(false)?;
    s.player_apply(
        key,
        v["revision"].as_i64().unwrap(),
        v["minute"].as_i64().unwrap(),
        a,
    )
}
fn enter(s: &mut Sim) -> u32 {
    submit(s, "enroll-player-01", Action::Enroll).unwrap()["actor"]
        .as_u64()
        .unwrap() as u32
}
#[test]
fn observation_enrollment_reopen_and_repeat_do_not_mint_people() {
    for seed in [17801, 17809] {
        let (_d, db, mut s) = world(seed, "entry");
        let before = s.player_view(false).unwrap();
        assert!(before["profile"].is_null());
        assert!(before.get("wallet_minor").is_none());
        assert_eq!(before, s.player_view(false).unwrap());
        let id = enter(&mut s);
        assert_eq!(s.world.residents.len(), 13);
        assert!(!s.world.residents[&id].real);
        let p = s.player_view(true).unwrap();
        assert_eq!(
            p["revision"].as_i64(),
            Some(before["revision"].as_i64().unwrap() + 1)
        );
        assert!(submit(&mut s, "another-enroll-02", Action::Enroll).is_err());
        drop(s);
        let mut s = Sim::open_saved(&db, pack(), brain()).unwrap();
        assert_eq!(
            s.player_receipt("enroll-player-01").unwrap().unwrap()["actor"],
            id
        );
        let retry = s
            .player_apply("enroll-player-01", -1, -1, Action::Enroll)
            .unwrap();
        assert_eq!(retry["actor"], id);
        assert!(
            s.player_apply(
                "enroll-player-01",
                -1,
                -1,
                Action::Post {
                    text: "другой".into()
                }
            )
            .is_err()
        );
        assert_eq!(p, s.player_view(true).unwrap());
    }
}
#[test]
fn transactional_failures_leave_neither_orphan_nor_receipt() {
    let (_d, db, s) = world(17817, "rollback");
    let original = s.player_view(false).unwrap();
    let c = rusqlite::Connection::open(&db).unwrap();
    c.execute_batch("CREATE TRIGGER refuse_receipt BEFORE INSERT ON meta WHEN NEW.key LIKE 'player178:req:%' BEGIN SELECT RAISE(ABORT,'fixture disk failure'); END;").unwrap();
    drop(s);
    let mut s = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert!(submit(&mut s, "will-rollback-01", Action::Enroll).is_err());
    assert_eq!(s.world.residents.len(), 12);
    assert_eq!(s.player_view(false).unwrap(), original);
    drop(s);
    let s = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(s.player_view(false).unwrap(), original);
    drop(s);
    c.execute_batch("DROP TRIGGER refuse_receipt").unwrap();
    let mut s = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(
        submit(&mut s, "will-rollback-01", Action::Enroll).unwrap()["accepted"],
        true
    );
}
#[test]
fn ordinary_order_requires_funds_and_retries_do_not_double_charge() {
    let (_d, _db, mut s) = world(17831, "order");
    let id = enter(&mut s);
    let order = Action::Order {
        category: "books_purchase".into(),
        tier: Tier::Standard,
    };
    // Boundary fixture at the judge input, not a claim about natural population balances.
    s.world.residents.get_mut(&id).unwrap().cash_minor = 0;
    let no = submit(&mut s, "insufficient-01", order.clone()).unwrap();
    assert_eq!(no["accepted"], false);
    assert_eq!(no["delta_minor"], 0);
    assert_eq!(no["event_refs"].as_array().unwrap().len(), 0);
    s.world.residents.get_mut(&id).unwrap().cash_minor = 1_000_000;
    assert_eq!(
        submit(&mut s, "insufficient-01", order.clone()).unwrap(),
        no
    );
    let yes = submit(&mut s, "ordinary-order-02", order.clone()).unwrap();
    assert_eq!(yes["accepted"], true);
    let delta = yes["delta_minor"].as_i64().unwrap();
    assert!(delta < 0);
    assert_eq!(s.world.residents[&id].cash_minor, 1_000_000 + delta);
    assert_eq!(
        s.player_apply("ordinary-order-02", -5, -5, order.clone())
            .unwrap(),
        yes
    );
    assert_eq!(s.world.residents[&id].cash_minor, 1_000_000 + delta);
    assert!(submit(&mut s, "busy-action-001", order).is_err());
}
#[test]
fn a_recipient_can_decline_and_private_body_never_enters_event_log() {
    let (_d, db, mut s) = world(17841, "mail");
    let id = enter(&mut s);
    let pid = s.player_view(true).unwrap()["contacts"][0]["id"]
        .as_u64()
        .unwrap() as u32;
    let private = "Письмо 178: только для вымышленного адресата";
    let dm = Action::Message {
        to: pid,
        text: private.into(),
    };
    s.world
        .residents
        .get_mut(&pid)
        .unwrap()
        .relations
        .insert(id, -0.8);
    assert_eq!(
        submit(&mut s, "declined-msg-001", dm.clone()).unwrap()["accepted"],
        false
    );
    assert_eq!(
        s.player_view(true).unwrap()["outbox"]
            .as_array()
            .unwrap()
            .len(),
        0
    );
    {
        let r = s.world.residents.get_mut(&pid).unwrap();
        r.relations.insert(id, 0.5);
        r.body.mood = 70.;
    }
    let yes = submit(&mut s, "accepted-msg-002", dm.clone()).unwrap();
    assert_eq!(yes["accepted"], true);
    assert!(
        !serde_json::to_string(&s.store.load_events().unwrap())
            .unwrap()
            .contains(private)
    );
    assert!(!s.player_view(false).unwrap().to_string().contains(private));
    assert_eq!(s.player_view(true).unwrap()["outbox"][0]["text"], private);
    assert_eq!(
        s.player_private_conversation(pid, id).unwrap()[0]["text"],
        private
    );
    assert_eq!(
        s.player_private_conversation(id, pid).unwrap()[0]["text"],
        private
    );
    let outsider = s
        .world
        .residents
        .keys()
        .copied()
        .find(|x| *x != id && *x != pid)
        .unwrap();
    assert!(s.player_private_conversation(outsider, pid).is_err());
    assert!(
        !s.player_private_conversation(outsider, id)
            .unwrap()
            .to_string()
            .contains(private)
    );
    assert_eq!(s.world.residents[&pid].life.messages_received, 1);
    drop(s);
    let mut s = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(s.player_apply("accepted-msg-002", -1, -1, dm).unwrap(), yes);
    assert_eq!(s.world.residents[&pid].life.messages_received, 1);
}
#[test]
fn site_stays_readable_after_feed_eviction_and_world_continues_without_player() {
    let (_d, db, mut s) = world(17855, "site");
    enter(&mut s);
    let a = Action::PublishSite {
        text: "Мастерская вымышленного героя".into(),
    };
    let yes = submit(&mut s, "first-local-site", a).unwrap();
    assert_eq!(yes["accepted"], true);
    let pid = s.world.posts.last().unwrap().id;
    let page = s.player_site(pid).unwrap().unwrap();
    assert_eq!(page["event_ref"], yes["event_refs"][0]);
    s.world.posts.clear();
    assert_eq!(s.player_site(pid).unwrap().unwrap(), page);
    assert!(s.player_site(pid + 1).unwrap().is_none());
    drop(s);
    let mut s = Sim::open_saved(&db, pack(), brain()).unwrap();
    let before = s.player_view(false).unwrap();
    let until = s.world.now.plus_days(8);
    s.run_until(until).unwrap();
    let after = s.player_view(false).unwrap();
    assert!(after["minute"].as_i64() > before["minute"].as_i64());
    assert!(after["revision"].as_i64() > before["revision"].as_i64());
    assert_eq!(s.player_site(pid).unwrap().unwrap(), page);
    assert!(
        s.player_apply(
            "stale-view-00001",
            before["revision"].as_i64().unwrap(),
            before["minute"].as_i64().unwrap(),
            Action::Post {
                text: "Устарело".into()
            }
        )
        .is_err()
    );
}

#[test]
fn only_published_registered_pages_are_openable_and_future_content_is_absent() {
    let (_d, _db, mut s) = world(17873, "visibility");
    let id = enter(&mut s);
    let rec = aiworld_core::world::PostRec {
        id: 991,
        author: id,
        text: "not an actual page".into(),
        topic: "Личный сайт".into(),
        likes: 0,
        comments: 0,
        at: s.world.now,
    };
    let mut future = rec.clone();
    future.id = 992;
    future.text = "future text".into();
    future.at = s.world.now.plus_days(1);
    s.world.posts.extend([rec, future]);
    let view = s.player_view(false).unwrap();
    assert_eq!(view["publications"][0]["site"], false);
    assert!(!view.to_string().contains("future text"));
    assert!(s.player_site(991).unwrap().is_none());
}

#[test]
fn unsupported_social_save_does_not_expose_profile_contact_wallet_or_site() {
    let (_d, db, mut s) = world(17891, "scope");
    enter(&mut s);
    let before = s.player_view(false).unwrap();
    let c = rusqlite::Connection::open(&db).unwrap();
    // Foreign-event marker, not a claim that a full V7 joint run took place.
    c.execute(
        "INSERT INTO events(t,kind,payload) VALUES(0,'boundary_v7','{}')",
        [],
    )
    .unwrap();
    assert!(s.player_view(false).is_err() && s.player_view(true).is_err());
    assert!(s.player_site(1).is_err() && s.player_receipt("enroll-player-01").is_err());
    assert!(
        s.player_apply(
            "wrong-world-001",
            before["revision"].as_i64().unwrap(),
            before["minute"].as_i64().unwrap(),
            Action::Post {
                text: "нет".into()
            }
        )
        .is_err()
    );
}

#[test]
fn second_open_writer_requires_reload_instead_of_using_a_new_head_with_stale_people() {
    let (_d, db, mut first) = world(17903, "two-opens");
    let mut second = Sim::open_saved(&db, pack(), brain()).unwrap();
    let old = second.player_view(false).unwrap();
    let id = enter(&mut first);
    assert!(second.player_view(true).is_err());
    assert!(
        second
            .player_apply(
                "different-enroll",
                old["revision"].as_i64().unwrap(),
                old["minute"].as_i64().unwrap(),
                Action::Enroll
            )
            .is_err()
    );
    drop(first);
    drop(second);
    let recovered = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(recovered.player_view(true).unwrap()["profile"]["id"], id);
    assert_eq!(recovered.world.residents.len(), 13);
}

#[test]
fn ordinary_incoming_chat_is_private_for_both_participants_live_and_after_replay() {
    use aiworld_core::{dossier::dossier, model::Primitive};
    let (_dir, db, mut sim) = world(178117, "ordinary-incoming");
    let hero = enter(&mut sim);
    let contacts = sim.player_view(true).unwrap()["contacts"]
        .as_array()
        .unwrap()
        .clone();
    let sender = contacts[0]["id"].as_u64().unwrap() as u32;
    let other = contacts[1]["id"].as_u64().unwrap() as u32;
    let at = sim.world.now;
    let ordinary = "Открытая контрольная записка о макете маяка";
    let private = "Вымышленное личное письмо про зелёную обсерваторию";
    for (to, body) in [(other, ordinary), (hero, private)] {
        let a = sim
            .act_now(
                sender,
                body,
                vec![Primitive::Message {
                    to,
                    text: body.into(),
                }],
                at,
            )
            .unwrap();
        assert!(a[0].ok, "{}", a[0].note);
    }
    let denied = sim
        .act_now(
            sender,
            private,
            vec![Primitive::Message {
                to: hero,
                text: private.into(),
            }],
            at,
        )
        .unwrap();
    assert!(
        !denied[0].ok,
        "ordinary anti-repeat rule still compares private content"
    );
    let check = |s: &Sim| {
        let events = s.store.load_events().unwrap();
        for who in [hero, sender, other] {
            let d = dossier(&s.world, &s.pack, who, &events)
                .unwrap()
                .to_string();
            assert!(
                !d.contains(private),
                "public dossier contains incoming chat body"
            );
        }
        let journal = serde_json::to_string(&events).unwrap();
        assert!(
            !journal.contains(private),
            "public event contains incoming chat"
        );
        assert!(
            journal.contains(ordinary),
            "ordinary NPC→NPC path must remain unchanged"
        );
        assert!(!s.player_view(false).unwrap().to_string().contains(private));
        let inbox = s.player_view(true).unwrap()["inbox"]
            .as_array()
            .unwrap()
            .clone();
        assert!(
            inbox
                .iter()
                .any(|m| m["from"] == sender && m["text"] == private)
        );
        for (viewer, peer) in [(hero, sender), (sender, hero)] {
            assert!(
                s.player_private_conversation(viewer, peer)
                    .unwrap()
                    .as_array()
                    .unwrap()
                    .iter()
                    .any(|m| m["from"] == sender && m["to"] == hero && m["text"] == private)
            );
        }
        assert!(
            !s.player_private_conversation(other, hero)
                .unwrap()
                .to_string()
                .contains(private)
        );
        assert!(s.player_private_conversation(other, sender).is_err());
        assert_eq!(s.world.residents[&hero].life.messages_received, 1);
    };
    check(&sim);
    drop(sim);
    let sim = Sim::open_saved(&db, pack(), brain()).unwrap();
    check(&sim);
    // Opt-in copy of this freshly generated synthetic fixture for a separate
    // real HTTP/Chromium run. fork_to refuses to overwrite an existing file.
    if let Some(path) = std::env::var_os("AIWORLD_178_INCOMING_FIXTURE") {
        sim.store.fork_to(Path::new(&path)).unwrap();
    }
}

#[test]
fn legacy_saves_open_unmodified_or_explain_why_draft_history_is_private() {
    use aiworld_core::{
        events::Event,
        model::{Delta, Primitive, ResolvedAction},
    };
    let (_dir, db, mut sim) = world(178119, "old-profile");
    let hero = enter(&mut sim);
    let before = sim.player_view(true).unwrap();
    let raw = sim.store.meta_get("player178:link:v1").unwrap().unwrap();
    let mut old: Value = serde_json::from_str(&raw).unwrap();
    old.as_object_mut().unwrap().remove("incoming");
    old.as_object_mut().unwrap().remove("private_format");
    sim.store
        .meta_set("player178:link:v1", &old.to_string())
        .unwrap();
    drop(sim);
    let sim = Sim::open_saved(&db, pack(), brain()).unwrap();
    assert_eq!(before, sim.player_view(true).unwrap());
    let body = "Синтетический текст старого черновика";
    let sender = before["contacts"][0]["id"].as_u64().unwrap() as u32;
    let mut a = ResolvedAction::new(Primitive::Message {
        to: hero,
        text: body.into(),
    });
    a.ok = true;
    a.effects.push((
        sender,
        Delta::Message {
            to: hero,
            text: body.into(),
        },
    ));
    sim.store
        .append(
            sim.world.now,
            &Event::ActionResolved {
                id: sender,
                intent: body.into(),
                actions: vec![a],
            },
        )
        .unwrap();
    let rows = sim.store.load_events().unwrap();
    drop(sim);
    let err = Sim::open_saved(&db, pack(), brain())
        .err()
        .unwrap()
        .to_string();
    assert!(err.contains("Оригинал не изменён"));
    let stored = aiworld_core::store::Store::open(&db)
        .unwrap()
        .load_events()
        .unwrap();
    assert_eq!(
        serde_json::to_value(stored).unwrap(),
        serde_json::to_value(rows).unwrap()
    );
}
