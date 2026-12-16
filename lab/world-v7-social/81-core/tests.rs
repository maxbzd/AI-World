use super::*;
use aiworld_core::{
    model::{GodOp, Primitive, ResolvedAction},
    time::SimTime,
};
use rusqlite::Connection;
use std::collections::BTreeMap;

fn fresh(seed: u64, n: u32) -> (Scratch, Sim) {
    let db = Scratch::new();
    let mut s = create(&db, seed, n);
    s.configure_social(Some(SAVE)).unwrap();
    (db, s)
}
fn reject(s: &mut Sim, who: u32, actor: Id, target: Id, cmd: Command) {
    let before = (s.world.digest(), visitor(s).revision());
    let r = request(s, actor, target, cmd);
    let nope = s.social_change(who, r).unwrap();
    assert!(!nope.accepted && nope.reason.is_some() && nope.event_ids.is_empty());
    assert_eq!(before, (s.world.digest(), visitor(s).revision()));
}
fn update(s: &mut Sim, who: u32, id: Id, handle: &str, vis: Visibility, disclose: bool) {
    execute(
        s,
        who,
        id,
        id,
        EditAccount {
            details: details(handle, vis, disclose),
        },
    );
}

#[test]
fn contract_restart_and_transfer() {
    let result = control(81001).unwrap();
    assert_eq!(result["audience"]["links"], 7);
    assert_eq!(result["audience"]["unique_known"], 5);
    assert!(result["locked"].get("counters").is_none());
    assert!(result["public"]["account"].get("owner_id").is_none());
    assert!(
        result["public"]["counters"]["active_7d"].is_null()
            && result["public"]["counters"].get("active_7d").is_none()
    );
    assert!(
        result["public"]["counters"]
            .get("followers_external_estimate")
            .unwrap()
            .is_null()
    );
    assert_eq!(result["fixture_83_89"]["likes_after_unlike"], 0);
    assert_eq!(result["fixture_83_89"]["reply_502"], json!([14, 501]));
    assert_eq!(result["confirmed_actions"][0]["kind"], "follow");
    assert_eq!(result["confirmed_actions"][1]["target_id"], 101);
    assert!(result["after_revocation"]["link"].is_null());
}
#[test]
fn aliases_services_distinct_addresses_and_owner_consent() {
    let (_db, mut s) = fresh(81001, 8);
    let mut apps = visitor(&s).apps();
    assert_eq!(
        apps.iter().map(|a| a.service_key).collect::<Vec<_>>(),
        [
            "x",
            "threads",
            "instagram",
            "tiktok",
            "youtube",
            "telegram",
            "discord"
        ]
    );
    apps[0].name = "Местное название".into();
    for key in ["X", " Twitter ", "X (Twitter)"] {
        assert_eq!(apps.iter().filter(|a| a.matches(key)).count(), 1);
    }
    assert!(apps[4].matches("YouTube Shorts"));
    for i in 1..=7 {
        enroll(&mut s, 1, i * 10 + 1, i, "@Same", Public);
        enroll(&mut s, 2, i * 10 + 2, i, "follower", Public);
    }
    enroll(&mut s, 1, 19, 1, "@other", Public);
    reject(&mut s, 1, 0, 18, registration(1, 1, "  @SaME ", Public));
    reject(&mut s, 2, 0, 18, registration(2, 1, "  @@Same ", Public));
    reject(&mut s, 2, 0, 18, registration(1, 1, "stolen", Public));
    reject(
        &mut s,
        1,
        0,
        ARCHIVE_OFFSET,
        registration(1, 1, "reserved", Public),
    );
    reject(
        &mut s,
        1,
        0,
        MAX_ID + 1,
        registration(1, 1, "rounded", Public),
    );
    reject(&mut s, 1, 0, 17, registration(1, HISTORY, "old", Public));
    reject(&mut s, 1, 11, 19, Follow {});
    execute(&mut s, 2, 32, 31, Follow {});
    execute(&mut s, 2, 62, 61, Follow {});
    for (a, b) in [(32, 21), (62, 71)] {
        reject(&mut s, 2, a, b, Follow {});
    }
    assert_eq!(as_view(&s, 1, 11).audience(&[21, 71]).unwrap().links, 0);
    assert_eq!(
        as_view(&s, 1, 11).audience(&[31, 61]).unwrap().unique_known,
        1
    );
    assert!(as_view(&s, 2, 12).audience(&[11]).is_err());
    assert!(visitor(&s).audience(&[11]).is_err());
    assert!(
        visitor(&s)
            .disclosed(Owner::Resident, 1, None, 20)
            .is_empty()
    );
    update(&mut s, 1, 19, "new_pen", Public, true);
    assert_eq!(visitor(&s).disclosed(Owner::Resident, 1, None, 20).len(), 1);
    assert_eq!(visitor(&s).account(19).unwrap().owner_id, Some(1));
    assert_eq!(visitor(&s).account(11).unwrap().owner_id, None);
    assert_eq!(visitor(&s).account(11).unwrap().handle, "same");
    execute(&mut s, 1, 51, 1, post("Выпуск", Format::LongVideo, Public));
    execute(
        &mut s,
        1,
        51,
        2,
        post("Короткое заметное видео", Format::ShortVideo, Public),
    );
    assert_eq!(
        visitor(&s)
            .profile(51, Tab::Posts, None, 50)
            .unwrap()
            .posts
            .len(),
        2
    );
    reject(&mut s, 1, 41, 3, post("wrong", Format::LongVideo, Public));
    reject(
        &mut s,
        1,
        11,
        3,
        post("unsupported group", Format::ShortText, Group),
    );
    execute(
        &mut s,
        1,
        31,
        3,
        post("<b>данные</b>", Format::Story, Public),
    );
    execute(&mut s, 1, 31, 4, post("фото", Format::Photo, Public));
    s.run_until(s.world.start.plus_minutes(1439)).unwrap();
    assert!(visitor(&s).material(3, 31, 3).is_some());
    s.run_until(s.world.start.plus_days(1)).unwrap();
    assert!(visitor(&s).material(3, 31, 3).is_none());
    assert!(visitor(&s).material(3, 31, 4).is_some());
}

#[test]
fn confidential_requests_old_links_and_account_closure() {
    let (db, mut s) = fresh(81001, 7);
    enroll(&mut s, 1, 11, 1, "pen", Followers);
    enroll(&mut s, 2, 12, 1, "friend", Public);
    enroll(&mut s, 3, 13, 1, "guest", Public);
    execute(
        &mut s,
        1,
        11,
        1,
        post("закрытый материал", Format::ShortText, Public),
    );
    reject(&mut s, 2, 12, 11, Follow {});
    execute(&mut s, 2, 12, 11, FollowRequest {});
    reject(&mut s, 2, 12, 11, FollowRequest {});
    assert!(as_view(&s, 2, 12).material(1, 11, 1).is_none());
    assert!(visitor(&s).profile(11, Tab::Requests, None, 1).is_err());
    assert_eq!(
        as_view(&s, 1, 11)
            .profile(11, Tab::Requests, None, 2)
            .unwrap()
            .accounts
            .len(),
        1
    );
    execute(&mut s, 1, 11, 12, Reject {});
    reject(&mut s, 1, 11, 12, Approve {});
    execute(&mut s, 2, 12, 11, FollowRequest {});
    execute(&mut s, 1, 11, 12, Approve {});
    assert!(as_view(&s, 2, 12).material(1, 11, 1).is_some());
    assert!(as_view(&s, 3, 13).material(1, 11, 1).is_none());
    execute(&mut s, 2, 12, 11, Unfollow {});
    assert!(as_view(&s, 2, 12).material(1, 11, 1).is_none());
    reject(&mut s, 2, 12, 11, Unfollow {});
    execute(&mut s, 2, 12, 11, FollowRequest {});
    execute(&mut s, 1, 11, 12, Block {});
    reject(&mut s, 1, 11, 12, Approve {});
    assert!(as_view(&s, 2, 12).account(11).is_none());
    execute(&mut s, 1, 11, 12, Unblock {});
    assert!(as_view(&s, 2, 12).material(1, 11, 1).is_none());
    update(&mut s, 1, 11, "pen", Public, true);
    execute(&mut s, 2, 12, 11, Follow {});
    update(&mut s, 1, 11, "pen", Followers, true);
    assert!(as_view(&s, 2, 12).material(1, 11, 1).is_none());
    assert!(visitor(&s).account(11).unwrap().owner_id.is_none());
    update(&mut s, 1, 11, "pen", Private, true);
    assert!(visitor(&s).account(11).is_none());
    execute(&mut s, 1, 11, 11, Close {});
    drop(s);
    let mut s = reopen(&db);
    assert!(visitor(&s).account(11).is_none());
    assert!(as_view(&s, 2, 12).material(1, 11, 1).is_none());
    reject(&mut s, 2, 0, 11, registration(2, 1, "new", Public));
    reject(&mut s, 2, 0, 15, registration(2, 1, "pen", Public));
}

#[test]
fn organization_named_editor_is_not_owner() {
    let db = Scratch::new();
    let s = create(&db, 81001, 7);
    let biz = Delta::FoundBusiness {
        id: 1,
        name: "Линия".into(),
        archetype: "cafe".into(),
        pitch: "Клуб".into(),
        fit: 0.3,
        capital_minor: 500000,
        city: "kyiv".into(),
        district: "podilskyi".into(),
        target_staff: 2,
        wage_minor: 300000,
    };
    s.store
        .append(
            s.world.now,
            &Event::Effects {
                id: 1,
                cause: "fixture".into(),
                effects: vec![(1, biz)],
            },
        )
        .unwrap();
    drop(s);
    let mut s = reopen(&db);
    let cmd = CreateAccount {
        app_id: 6,
        owner_kind: Owner::Business,
        owner_id: 1,
        details: details("line", Public, true),
    };
    reject(&mut s, 2, 0, 80, cmd.clone());
    execute(&mut s, 1, 0, 80, cmd);
    assert_eq!(
        visitor(&s).account(80).unwrap().owner_kind,
        Some(Owner::Business)
    );
    reject(&mut s, 2, 80, 1, post("чужое", Format::Channel, Public));
    execute(&mut s, 1, 80, 2, GrantEditor {});
    reject(&mut s, 2, 80, 80, Close {});
    reject(&mut s, 2, 80, 3, GrantEditor {});
    execute(
        &mut s,
        2,
        80,
        1,
        post("Из редакции", Format::Channel, Public),
    );
    enroll(&mut s, 3, 83, 6, "p3", Public);
    execute(&mut s, 1, 80, 83, Follow {});
    let a = as_view(&s, 3, 83).audience(&[83]).unwrap();
    assert_eq!((a.links, a.organization_links, a.unique_known), (1, 1, 0));
    drop(s);
    let mut s = reopen(&db);
    execute(
        &mut s,
        2,
        80,
        2,
        post("Вторая запись", Format::Channel, Public),
    );
    execute(&mut s, 1, 80, 2, RevokeEditor {});
    reject(&mut s, 2, 80, 3, post("лишнее", Format::Channel, Public));
    let end = Event::BusinessClosed {
        id: 1,
        reason: "fixture".into(),
    };
    s.store.append(s.world.now, &end).unwrap();
    drop(s);
    let mut s = reopen(&db);
    assert!(visitor(&s).account(80).is_none());
    assert_eq!(as_view(&s, 3, 83).audience(&[83]).unwrap().links, 0);
    reject(
        &mut s,
        1,
        80,
        3,
        post("после закрытия", Format::Channel, Public),
    );
}

#[test]
fn stable_keyset_scoped_cursor_and_read_purity() {
    let (db, mut s) = fresh(81001, 10);
    enroll(&mut s, 1, 11, 1, "A", Public);
    for i in 2..=8 {
        enroll(&mut s, i, 10 + Id::from(i), 1, &format!("b{i}"), Public);
        execute(&mut s, i, 10 + Id::from(i), 11, Follow {});
    }
    let snap = || {
        (
            s.world.digest(),
            s.world.now,
            s.store.llm_call_count().unwrap(),
            visitor(&s).revision(),
        )
    };
    let before = snap();
    let first = visitor(&s).profile(11, Tab::Followers, None, 3).unwrap();
    let cursor = first.next_cursor.as_deref();
    assert_eq!(first.accounts.len(), 3);
    for limit in [0, MAX_PAGE + 1, usize::MAX] {
        assert!(visitor(&s).profile(11, Tab::Posts, None, limit).is_err());
    }
    assert!(visitor(&s).profile(11, Tab::Following, cursor, 3).is_err());
    assert!(visitor(&s).profile(12, Tab::Followers, cursor, 3).is_err());
    assert!(
        visitor(&s)
            .profile(11, Tab::Followers, Some("broken"), 3)
            .is_err()
    );
    assert!(
        as_view(&s, 2, 12)
            .profile(11, Tab::Followers, cursor, 3)
            .is_err()
    );
    assert_eq!(snap(), before);
    drop(s);
    let mut s = reopen(&db);
    execute(&mut s, 8, 18, 11, Unfollow {});
    execute(&mut s, 3, 13, 11, Unfollow {});
    execute(&mut s, 3, 13, 11, Follow {});
    let rest = visitor(&s).profile(11, Tab::Followers, cursor, 10).unwrap();
    assert_eq!(
        rest.accounts
            .iter()
            .map(|a| a.account_id)
            .collect::<Vec<_>>(),
        [15, 14, 12]
    );
    s.configure_social(Some("other-world")).unwrap();
    assert!(visitor(&s).profile(11, Tab::Followers, cursor, 3).is_err());
}

#[test]
fn malformed_and_stale_requests_two_writers_loss_and_off() {
    let (db, mut s) = fresh(81001, 7);
    let mut another = reopen(&db);
    let r = request(&s, 0, 11, registration(1, 1, "A", Public));
    let expected: Request = serde_json::from_slice(&serde_json::to_vec(&r).unwrap()).unwrap();
    assert_eq!(r, expected);
    let mut forged = serde_json::to_value(&r).unwrap();
    forged["payload"]["owner_kind"] = "system".into();
    assert!(
        !s.social_change(1, serde_json::from_value(forged).unwrap())
            .unwrap()
            .accepted
    );
    let mut wrong = r.clone();
    wrong.world_id = "not-this".into();
    assert_eq!(
        s.social_change(1, wrong).unwrap().reason,
        Some("wrong_world")
    );
    let mut stale = r.clone();
    stale.expected_revision -= 1;
    assert_eq!(
        s.social_change(1, stale).unwrap().reason,
        Some("stale_revision")
    );
    let start = s.world.digest();
    s.store.begin().unwrap();
    assert!(s.social_change(1, r.clone()).is_err());
    s.store.rollback().unwrap();
    assert_eq!(s.world.digest(), start);
    let a = s.social_change(1, r.clone()).unwrap();
    assert!(a.accepted);
    assert_eq!(
        another.social_change(1, r.clone()).unwrap().reason,
        Some("stale_revision")
    );
    assert!(visitor(&another).account(11).is_none());
    drop(another);
    assert_eq!(
        s.social_change(2, r.clone()).unwrap().reason,
        Some("request_conflict")
    );
    let mut changed = r.clone();
    changed.target_id = 12;
    assert_eq!(
        s.social_change(1, changed).unwrap().reason,
        Some("request_conflict")
    );
    let saved = s.world.digest();
    s.configure_social(None).unwrap();
    assert!(s.world.social_view(Viewer::Observer).is_none());
    assert_eq!(s.social_change(1, r.clone()).unwrap().reason, Some("off"));
    assert_eq!(saved, s.world.digest());
    drop(s);
    let mut after = reopen(&db);
    assert_eq!(after.social_change(1, r).unwrap(), a);
    assert_eq!(saved, after.world.digest());
}

#[test]
fn reject_forged_header_permissions_duplicate_and_truncated_tail() {
    for sql in [
        "UPDATE events SET payload=json_set(payload,'$.record.principal',3) WHERE kind='social_v7'",
        "UPDATE events SET payload=json_set(payload,'$.record.app_id',7) WHERE kind='social_v7'",
        "UPDATE events SET payload=json_set(payload,'$.record.request.expected_revision',99999) WHERE kind='social_v7'",
        "UPDATE events SET payload=json_set(payload,'$.record.event_id',9007199254740992) WHERE kind='social_v7'",
        "INSERT INTO events(t,kind,subject,payload) SELECT t,kind,subject,payload FROM events WHERE kind='social_v7'",
        "DELETE FROM events WHERE kind='social_v7'",
    ] {
        let (db, mut s) = fresh(81001, 7);
        enroll(&mut s, 1, 11, 1, "pen", Public);
        drop(s);
        Connection::open(&db.0).unwrap().execute_batch(sql).unwrap();
        assert!(Sim::open_saved(&db.0, pack(), brain()).is_err(), "{sql}");
    }
}

#[test]
fn historical_exposure_never_invents_an_actor_or_leaks_a_future_post() {
    let db = Scratch::new();
    let s = create(&db, 81001, 7);
    scripted_history(&s);
    let mut action = ResolvedAction::new(Primitive::Post {
        text: "будущее".into(),
        topic: "art".into(),
    });
    action.effects = vec![(
        2,
        Delta::Post {
            id: 101,
            text: "будущее".into(),
            topic: "art".into(),
            likes: 9,
            comments: 2,
            new_followers: 4,
        },
    )];
    s.store
        .append(
            s.world.now.plus_days(1),
            &Event::ActionResolved {
                id: 2,
                intent: "fixture".into(),
                actions: vec![action],
            },
        )
        .unwrap();
    drop(s);
    let mut s = reopen(&db);
    assert!(visitor(&s).account(historical_id(2)).is_none());
    assert!(
        visitor(&s)
            .material(HISTORY, historical_id(2), 101)
            .is_none()
    );
    s.god(
        vec![7],
        vec![GodOp::SetFollowers { n: 0 }],
        "inconsistent legacy total",
    )
    .unwrap();
    let history = visitor(&s)
        .profile(historical_id(7), Tab::Followers, None, 50)
        .unwrap();
    assert_eq!(history.accounts.len(), 1);
    assert_eq!(history.counters.unwrap().followers_external_estimate, None);
    assert_eq!(
        visitor(&s)
            .material(HISTORY, historical_id(7), 1)
            .unwrap()
            .estimated_likes,
        Some(31)
    );
    s.run_until(s.world.start.plus_days(1)).unwrap();
    assert!(
        visitor(&s)
            .material(HISTORY, historical_id(2), 101)
            .is_some()
    );
}

#[test]
fn overlap_120_plus_80_is_165_not_an_external_estimate() {
    let (_db, mut s) = fresh(81150, 166);
    enroll(&mut s, 1, 11, 1, "desk", Public);
    enroll(&mut s, 1, 21, 2, "desk", Public);
    for (app, owner, range) in [(1, 11, 2..=121), (2, 21, 87..=166)] {
        for i in range {
            let id = app * 1000 + Id::from(i);
            enroll(&mut s, i, id, app, &format!("p{i}"), Public);
            execute(&mut s, i, id, owner, Follow {});
        }
    }
    let a = as_view(&s, 1, 11).audience(&[11, 21]).unwrap();
    assert_eq!((a.links, a.unique_known, a.unique_total), (200, 165, None));
    enroll(&mut s, 2, 8888, 1, "second", Public);
    execute(&mut s, 2, 8888, 11, Follow {});
    let b = as_view(&s, 1, 11).audience(&[11, 21]).unwrap();
    assert_eq!((b.links, b.unique_known), (201, 165));
}

#[test]
fn sponsor_path_one_actual_payment_not_per_platform() {
    let old = Scratch::new();
    let new = Scratch::new();
    let mut s = create(&old, 81001, 8);
    s.run_until(s.world.start.plus_days(4)).unwrap();
    let n = s.pack.social.sponsorship_min_followers + 5000;
    s.god(
        vec![1],
        vec![GodOp::SetFollowers { n }],
        "synthetic sponsorship",
    )
    .unwrap();
    let effect = Delta::Post {
        id: s.world.next_post_id(),
        text: "Месяц".into(),
        topic: "art".into(),
        likes: 15,
        comments: 2,
        new_followers: 0,
    };
    s.store
        .append(
            s.world.now,
            &Event::Effects {
                id: 1,
                cause: "fixture".into(),
                effects: vec![(1, effect)],
            },
        )
        .unwrap();
    s.fork(&new.0, None).unwrap();
    drop(s);
    let mut old_world = Sim::open_saved(&old.0, pack(), brain()).unwrap();
    let mut new_world = reopen(&new);
    for app in [1, 2] {
        enroll(&mut new_world, 1, app * 10 + 1, app, "worker", Public);
        enroll(&mut new_world, 2, app * 10 + 2, app, "reader", Public);
        execute(&mut new_world, 2, app * 10 + 2, app * 10 + 1, Follow {});
        let id = new_world.world.next_post_id();
        execute(
            &mut new_world,
            1,
            app * 10 + 1,
            Id::from(id),
            post("Отдельно", Format::ShortText, Public),
        );
    }
    let end = old_world.world.start.plus_days(32);
    for sim in [&mut old_world, &mut new_world] {
        sim.run_until(end).unwrap();
    }
    let payments = |sim: &Sim| {
        sim.store
            .load_events()
            .unwrap()
            .into_iter()
            .filter_map(|(t, ev)| match ev {
                Event::CreatorIncome {
                    id: 1,
                    amount_minor,
                    followers,
                } => Some((t, amount_minor, followers)),
                _ => None,
            })
            .collect::<Vec<(SimTime, i64, u32)>>()
    };
    assert_eq!(payments(&old_world).len(), 1);
    assert!(payments(&old_world)[0].1 > 0);
    assert_eq!(payments(&old_world), payments(&new_world));
    assert_eq!(
        old_world.world.residents[&1].cash_minor,
        new_world.world.residents[&1].cash_minor
    );
    eprintln!("sponsor A/B: {:?}", payments(&new_world));
    drop(new_world);
    assert_eq!(payments(&old_world), payments(&reopen(&new)));
}

#[test]
fn raw_server_feed_has_no_identity_or_payload() {
    let (db, mut s) = fresh(81001, 7);
    let before = events_db::last_seq(&db.0).unwrap();
    enroll(&mut s, 1, 11, 1, "secret_alias", Private);
    execute(
        &mut s,
        1,
        11,
        1,
        post("private content", Format::ShortText, Private),
    );
    let (rows, last) = events_db::events_after(&db.0, before, 20).unwrap();
    assert_eq!(last, before + 2);
    assert_eq!(rows.len(), 2);
    for row in rows {
        assert_eq!(row["payload"], json!({"type":"social_v7"}));
        assert_eq!(row["subject"], json!(null));
    }
    assert!(
        s.store
            .events_of(1, true, 100)
            .unwrap()
            .iter()
            .all(|(_, e)| !matches!(e, Event::SocialV7 { .. }))
    );
}

#[test]
fn private_registration_must_not_create_invisible_requests() {
    let (_db, mut s) = fresh(81001, 7);
    enroll(&mut s, 1, 11, 1, "creator", Followers);
    enroll(&mut s, 2, 12, 1, "anonymous", Private);
    reject(&mut s, 2, 12, 11, FollowRequest {});
    update(&mut s, 2, 12, "anonymous", Public, false);
    execute(&mut s, 2, 12, 11, FollowRequest {});
    update(&mut s, 2, 12, "anonymous", Private, false);
    reject(&mut s, 1, 11, 12, Approve {});
}

#[test]
fn loosening_does_not_erase_approvals_or_convert_pending_requests() {
    let (_db, mut s) = fresh(81001, 7);
    enroll(&mut s, 1, 11, 1, "creator", Followers);
    for i in [2, 3] {
        enroll(
            &mut s,
            i,
            10 + Id::from(i),
            1,
            &format!("reader{i}"),
            Public,
        );
        execute(&mut s, i, 10 + Id::from(i), 11, FollowRequest {});
    }
    execute(&mut s, 1, 11, 12, Approve {});
    update(&mut s, 1, 11, "creator", Public, false);
    let view = as_view(&s, 1, 11);
    assert_eq!(view.audience(&[11]).unwrap().links, 1);
    assert!(
        view.profile(11, Tab::Requests, None, 20)
            .unwrap()
            .accounts
            .is_empty()
    );
    execute(&mut s, 3, 13, 11, Follow {});
}

#[test]
fn duplicate_raw_projection_cannot_change_revision() {
    let (_db, mut s) = fresh(81001, 7);
    enroll(&mut s, 1, 11, 1, "pen", Public);
    let (t, event) = s.store.load_events().unwrap().pop().unwrap();
    let revision = visitor(&s).revision();
    s.world.apply(t, &event);
    assert_eq!(visitor(&s).revision(), revision);
}

#[test]
fn archived_posts_survive_ring_buffer_eviction() {
    let db = Scratch::new();
    let s = create(&db, 81001, 7);
    let effects = (1..=450)
        .map(|id| {
            (
                7,
                Delta::Post {
                    id,
                    text: id.to_string(),
                    topic: "art".into(),
                    likes: 3,
                    comments: 1,
                    new_followers: 2,
                },
            )
        })
        .collect();
    s.store
        .append(
            s.world.now,
            &Event::Effects {
                id: 7,
                cause: "fixture".into(),
                effects,
            },
        )
        .unwrap();
    drop(s);
    let s = reopen(&db);
    assert!(s.world.posts.iter().all(|p| p.id != 1));
    assert!(visitor(&s).material(HISTORY, historical_id(7), 1).is_some());
    assert_eq!(
        visitor(&s)
            .profile(historical_id(7), Tab::Posts, None, 50)
            .unwrap()
            .posts
            .len(),
        50
    );
}

#[test]
fn active_windows_ignore_profile_reads() {
    let (db, mut s) = fresh(81001, 7);
    enroll(&mut s, 1, 11, 1, "creator", Public);
    enroll(&mut s, 2, 12, 1, "reader", Public);
    execute(&mut s, 2, 12, 11, Follow {});
    for (day, week, month) in [(0, 1, 1), (7, 0, 1), (30, 0, 0)] {
        s.run_until(s.world.start.plus_days(day)).unwrap();
        let _ = as_view(&s, 2, 12).profile(11, Tab::Posts, None, 5).unwrap();
        let c = as_view(&s, 1, 11)
            .profile(11, Tab::Posts, None, 5)
            .unwrap()
            .counters
            .unwrap();
        assert_eq!(
            (c.active_7d, c.active_30d),
            (Some(Some(week)), Some(Some(month)))
        );
    }
    let digest = s.world.digest();
    drop(s);
    assert_eq!(reopen(&db).world.digest(), digest);
}

#[test]
fn replay_and_invariants_after_mixed_commands() {
    let (db, mut s) = fresh(81001, 10);
    for app in 1..=2 {
        for person in 1..=10 {
            enroll(
                &mut s,
                person,
                app * 100 + Id::from(person),
                app,
                &format!("handle{person}"),
                Public,
            );
        }
    }
    let mut state = 81u64;
    let mut step = |max| {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        (state >> 24) % max
    };
    let mut accepted = 0;
    for i in 1..=1000 {
        let base = (step(2u64) + 1) * 100;
        let who = step(10) + 1;
        let actor = base + who;
        let mut peer = base + step(10) + 1;
        let cmd = match step(12) {
            0..=2 => Follow {},
            3 => Unfollow {},
            4 => FollowRequest {},
            5 => Approve {},
            6 => Reject {},
            7 => Block {},
            8 => Unblock {},
            9 => Revoke {},
            _ => {
                peer = actor;
                let vis = [Public, Followers, Private][step(3) as usize];
                EditAccount {
                    details: details(&format!("handle{who}"), vis, false),
                }
            }
        };
        let r = request(&s, actor, peer, cmd);
        let revision = visitor(&s).revision();
        let yes = s.world.validate_social(who as u32, &r).is_ok();
        let result = s.social_change(who as u32, r.clone()).unwrap();
        assert_eq!(result.accepted, yes);
        assert_eq!(visitor(&s).revision(), revision + Id::from(yes));
        if yes {
            accepted += 1;
            assert_eq!(s.social_change(who as u32, r).unwrap(), result);
        }
        s.world.audit_social().unwrap();
        if i % 200 == 0 {
            let digest = s.world.digest();
            drop(s);
            s = reopen(&db);
            assert_eq!(s.world.digest(), digest);
            s.world.audit_social().unwrap();
        }
    }
    assert!(accepted > 100 && accepted < 800);
    eprintln!("mixed: {accepted} accepted, {} rejected", 1000 - accepted);
}

#[test]
fn heldout_next_page_after_permission_change_and_new_alias() {
    let (db, mut s) = fresh(81991, 9);
    enroll(&mut s, 7, 6408, 6, "Gallery", Followers);
    enroll(&mut s, 6, 212, 6, "viewer", Public);
    execute(&mut s, 6, 212, 6408, FollowRequest {});
    execute(&mut s, 7, 6408, 212, Approve {});
    for id in 1..=5 {
        execute(
            &mut s,
            7,
            6408,
            id,
            post(&format!("Снимок №{id}"), Format::Channel, Followers),
        );
    }
    let page = as_view(&s, 6, 212)
        .profile(6408, Tab::Posts, None, 2)
        .unwrap();
    let cursor = page.next_cursor.as_deref();
    assert!(cursor.is_some());
    update(&mut s, 7, 6408, "new_gallery", Followers, false);
    let next = as_view(&s, 6, 212)
        .profile(6408, Tab::Posts, cursor, 2)
        .unwrap();
    assert_eq!(next.account.handle, "new_gallery");
    assert_eq!(
        next.posts.iter().map(|p| p.post_id).collect::<Vec<_>>(),
        vec![3, 2]
    );
    execute(&mut s, 7, 6408, 212, Revoke {});
    drop(s);
    let mut s = reopen(&db);
    assert!(
        as_view(&s, 6, 212)
            .profile(6408, Tab::Posts, cursor, 2)
            .is_err()
    );
    assert!(as_view(&s, 6, 212).material(6, 6408, 1).is_none());
    execute(&mut s, 6, 212, 6408, FollowRequest {});
    drop(s);
    let mut s = reopen(&db);
    execute(&mut s, 6, 212, 6408, Unfollow {});
    reject(&mut s, 7, 6408, 212, Approve {});
    s.world.audit_social().unwrap();
}

#[test]
fn group_scope_requires_its_own_authority_even_for_a_channel_owner() {
    let (_db, mut s) = fresh(81001, 7);
    enroll(&mut s, 1, 61, 6, "channel", Public);
    let view = as_view(&s, 1, 61);
    assert!(!view.can_read(6, 61, Group));
    assert!(!view.can_read(7, 61, Public));
    assert!(view.can_read(6, 61, Private));
}

#[test]
fn stale_live_reader_cannot_use_a_revoked_link_from_another_process() {
    let (db, mut writer) = fresh(81001, 7);
    enroll(&mut writer, 1, 11, 1, "author", Public);
    enroll(&mut writer, 2, 12, 1, "reader", Public);
    execute(
        &mut writer,
        1,
        11,
        1,
        post("секрет", Format::ShortText, Followers),
    );
    execute(&mut writer, 2, 12, 11, Follow {});
    let reader = reopen(&db);
    let actor = Viewer::As {
        resident: 2,
        account: 12,
    };
    assert!(
        reader
            .checked_social_view(actor)
            .unwrap()
            .unwrap()
            .material(1, 11, 1)
            .is_some()
    );
    execute(&mut writer, 1, 11, 12, Revoke {});
    assert!(reader.checked_social_view(actor).is_err());
    drop(reader);
    let current = reopen(&db);
    assert!(
        current
            .checked_social_view(actor)
            .unwrap()
            .unwrap()
            .material(1, 11, 1)
            .is_none()
    );
    assert!(
        current
            .checked_social_view(Viewer::As {
                resident: 3,
                account: 12
            })
            .unwrap()
            .is_none()
    );
}

#[test]
fn identity_delegation_is_scoped_and_does_not_publish_owners() {
    let (db, mut s) = fresh(81001, 7);
    let high = ARCHIVE_OFFSET - 1;
    assert_eq!(s.world.next_social_account_id(), Some(1));
    enroll(&mut s, 1, high, 6, "name", Public);
    let id = s.world.next_social_account_id().unwrap();
    assert_eq!(id, 1);
    enroll(&mut s, 1, id, 6, "pen", Public);
    assert_eq!(s.world.next_social_account_id(), Some(2));
    execute(&mut s, 1, id, 2, GrantEditor {});
    assert_eq!(s.social_role(SAVE, 1, 6, id).unwrap(), Some(Role::Owner));
    assert_eq!(s.social_role(SAVE, 2, 6, id).unwrap(), Some(Role::Editor));
    assert_eq!(s.social_role(SAVE, 2, 6, high).unwrap(), None);
    assert_eq!(s.social_role("other", 1, 6, id).unwrap(), None);
    assert_eq!(s.social_role(SAVE, 1, 7, id).unwrap(), None);
    assert!(visitor(&s).account(id).unwrap().owner_id.is_none());
    drop(s);
    let mut s = reopen(&db);
    assert_eq!(s.social_role(SAVE, 2, 6, id).unwrap(), Some(Role::Editor));
    execute(&mut s, 1, id, 2, RevokeEditor {});
    execute(&mut s, 1, id, 3, GrantEditor {});
    assert_eq!(s.social_role(SAVE, 2, 6, id).unwrap(), None);
    assert_eq!(s.social_role(SAVE, 3, 6, id).unwrap(), Some(Role::Editor));
    execute(&mut s, 1, id, id, Close {});
    assert_eq!(s.social_role(SAVE, 3, 6, id).unwrap(), None);
    assert_eq!(s.world.next_social_account_id(), Some(2));
}
