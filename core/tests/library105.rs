//! #105: run with cargo test -p aiworld-core --test library105
include!("../../lab/internet-2027/105-library/helpers.rs");
use aiworld_core::model::Primitive;
use lib::Reason::{Applied, Unavailable};
use rusqlite::Connection;

#[test]
fn fails_closed_and_sql_abort_leaves_no_file_or_charge() {
    let (path, mut s, a, b) = create(10520);
    let request = input(&s, a, save("Closed", Permit::Private, None));
    let hash = s.world.digest();
    let rev = s.world.journal_revision;
    assert!(s.read_library(Access::Disabled, |_| ()).is_err());
    for actor in [
        Access::Disabled,
        Access::Observer(WORLD),
        access(b),
        Access::Player {
            world_id: "fork",
            actor: a,
        },
    ] {
        assert!(!s.library_command(actor, request.clone()).unwrap().accepted);
    }
    s.store.begin().unwrap();
    assert!(s.library_command(access(a), request.clone()).is_err());
    s.store.rollback().unwrap();
    let c = Connection::open(&path.0).unwrap();
    c.execute_batch("CREATE TRIGGER reject_library BEFORE INSERT ON events WHEN NEW.kind='library' BEGIN SELECT RAISE(ABORT,'simulated failure'); END;").unwrap();
    assert!(s.library_command(access(a), request.clone()).is_err());
    assert_eq!(hash, s.world.digest());
    assert_eq!(rev, re(&path).world.journal_revision);
    c.execute_batch("DROP TRIGGER reject_library").unwrap();
    drop(c);
    let t = s
        .library_command(access(a), request.clone())
        .unwrap()
        .result
        .unwrap();
    let mut after = re(&path);
    assert_eq!(after.world.digest(), s.world.digest());
    assert_eq!(
        after.library_command(access(a), request).unwrap().reason,
        Reason::Replayed
    );
    assert_eq!(get(&after, b, &t), None);
    assert_eq!(get(&after, a, &t).unwrap(), "Closed");
    assert!(
        !after
            .read_library(access(b), |v| v.snapshot())
            .unwrap()
            .to_string()
            .contains("Closed")
    );
}

#[test]
fn private_duplicate_does_not_follow_the_other_documents_rights() {
    let (path, mut s, a, b) = create(10521);
    let public = call(&mut s, a, save("Public", Permit::Reuse, None), Applied)
        .result
        .unwrap();
    let secret = call(&mut s, a, save("Secret", Permit::Private, None), Applied)
        .result
        .unwrap();
    let other = call(&mut s, b, save("Public", Permit::View, None), Applied)
        .result
        .unwrap();
    let q = |id| {
        s.read_library(access(id), |v| {
            v.snapshot()["quota"]["used"].as_u64().unwrap()
        })
        .unwrap()
    };
    assert_eq!(q(a), 342 + 2 * 11);
    assert_eq!(q(b), 342 + 11);
    assert!(
        s.read_library(access(a), |v| v.article(&other))
            .unwrap()
            .is_none()
    );
    let v2 = call(
        &mut s,
        a,
        save("Latest", Permit::Reuse, Some(public.clone())),
        Applied,
    )
    .result
    .unwrap();
    assert_eq!(v2.version, 2);
    assert_eq!(get(&s, b, &public).unwrap(), "Public");
    assert!(get(&s, b, &secret).is_none());
    let older = re(&path);
    call(&mut s, a, Action::Withdraw { target: v2.clone() }, Applied);
    assert!(older.read_library(access(b), |v| v.open(&public)).is_err());
    let s = re(&path);
    for t in [public, v2, secret] {
        assert!(get(&s, b, &t).is_none());
        assert!(
            s.read_library(access(b), |v| v.media(&t).is_none())
                .unwrap()
        );
    }
    assert_eq!(get(&s, b, &other).unwrap(), "Public");
}

#[test]
fn contributor_cannot_probe_unpublished_pins_or_take_over_a_private_board() {
    let (_path, mut s, a, b) = create(10522);
    let t = call(&mut s, a, save("A", Permit::Reuse, None), Applied)
        .result
        .unwrap();
    let album = call(
        &mut s,
        b,
        Action::Album {
            title: "Pair".into(),
        },
        Applied,
    )
    .event_refs[0];
    call(
        &mut s,
        b,
        Action::Editor {
            album,
            resident: Some(a),
        },
        Applied,
    );
    call(
        &mut s,
        a,
        Action::Pin {
            album,
            target: t.clone(),
        },
        Applied,
    );
    call(
        &mut s,
        b,
        Action::Cover {
            album,
            target: Some(t.clone()),
        },
        Applied,
    );
    call(&mut s, a, Action::Withdraw { target: t.clone() }, Applied);
    let hidden = s.read_library(access(b), |v| v.snapshot()).unwrap();
    assert!(hidden["albums"][0]["cover"].is_null());
    assert_eq!(hidden["albums"][0]["items"], serde_json::json!([]));
    call(
        &mut s,
        b,
        Action::Remove {
            album,
            target: t.clone(),
        },
        Unavailable,
    );
    call(
        &mut s,
        b,
        Action::Editor {
            album,
            resident: None,
        },
        Applied,
    );
    call(
        &mut s,
        a,
        Action::Editor {
            album,
            resident: Some(a),
        },
        Unavailable,
    );
    assert_eq!(
        s.read_library(access(a), |v| v.snapshot()["albums"].clone())
            .unwrap(),
        serde_json::json!([])
    );
}

#[test]
fn real_published_song_is_not_an_audio_file() {
    let (path, mut s, a, _) = create(10523);
    let title = "Melody in the park";
    let now = s.world.now;
    let action = s
        .act_now(
            a,
            "compose",
            vec![Primitive::CreateWork {
                work: "song".into(),
                title: title.into(),
            }],
            now,
        )
        .unwrap();
    assert!(action[0].ok);
    let work_id = Some(s.world.residents[&a].works[0].id);
    let describe = |name: &str| Action::Save {
        previous: None,
        title: name.into(),
        note: String::new(),
        permit: Permit::View,
        item: Item::Description { work_id },
    };
    call(&mut s, a, describe(title), Unavailable);
    s.run_until(now.plus_days(33)).unwrap();
    call(&mut s, a, describe("wrong"), Unavailable);
    let target = call(&mut s, a, describe(title), Applied).result.unwrap();
    let s = re(&path);
    s.read_library(Access::Observer(WORLD), |v| {
        let card = v.open(&target).unwrap();
        assert_eq!(card.work_id, work_id);
        assert!(card.mime.is_none() && v.media(&target).is_none());
    })
    .unwrap();
}

#[test]
fn bad_file_on_disk_is_refused_even_on_raw_replay() {
    let (path, mut s, a, _) = create(10524);
    call(&mut s, a, save("A", Permit::Reuse, None), Applied);
    drop(s);
    let c = Connection::open(&path.0).unwrap();
    assert_eq!(c.execute("UPDATE events SET payload=json_set(payload,'$.record.file.bytes[0]',0) WHERE kind='library'",[]).unwrap(),1);
    drop(c);
    assert!(Sim::open_saved(&path.0, pack(), brain()).is_err());
    assert!(Sim::open(&path.0, pack(), brain()).is_err());
}
