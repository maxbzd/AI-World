include!("../../lab/internet-2027/136-creative/common.rs");
use Action::*;
use Reason::*;
use rusqlite::Connection;
#[test]
fn coauthor_revocation_removes_all_paths_and_survives_reopen() {
    let (t, mut s, [a, b, c, d]) = setup(13601);
    let board = joint(&mut s, a, b);
    let solo = draw(&mut s, d, 3);
    let other = write(&mut s, d, make(solo, None));
    write(&mut s, d, Publish { board: other });
    let projected = observer(&s);
    assert_eq!(projected["cases"].as_array().unwrap().len(), 2);
    for person in [a, b] {
        assert_eq!(
            projected["profiles"][person.to_string()],
            serde_json::json!([board])
        );
    }
    assert_eq!(projected["shots"][0]["author"], b);
    assert_eq!(projected["cases"][0]["blocks"][1]["author"], b);
    assert!(projected.get("drafts").is_none());
    let invitation = write(
        &mut s,
        c,
        Invite {
            board,
            recipient: a,
        },
    );
    assert_eq!(view(&s, a)["letters"][0]["id"], invitation);
    assert!(view(&s, b)["letters"].as_array().unwrap().is_empty());
    let mut s = open(&t);
    write(&mut s, b, Withdraw { board });
    let mut s = open(&t);
    let now = observer(&s);
    assert_eq!(now["profiles"], serde_json::json!({d.to_string():[other]}));
    assert_eq!(now["cases"][0]["id"], other);
    assert_eq!(now["shots"], serde_json::json!([]));
    for person in [a, b, c, d] {
        assert_eq!(view(&s, person)["letters"], serde_json::json!([]));
    }
    reject(
        &mut s,
        c,
        Invite {
            board,
            recipient: a,
        },
        Unavailable,
    );
    reject(
        &mut s,
        a,
        Answer {
            invitation,
            accept: true,
        },
        Unavailable,
    );
    reject(&mut s, b, Withdraw { board }, Unavailable);
}

#[test]
fn no_implicit_consent_or_forged_role() {
    let (_t, mut s, [a, b, c, _]) = setup(13602);
    let x = draw(&mut s, a, 4);
    let y = draw(&mut s, b, 5);
    reject(&mut s, b, make(x, None), Unavailable);
    let board = write(&mut s, a, make(x, Some(b)));
    reject(&mut s, a, Publish { board }, Unavailable);
    reject(&mut s, a, make(x, None), Duplicate);
    reject(&mut s, c, join(board, y), Unavailable);
    reject(&mut s, b, join(board, x), Unavailable);
    assert!(!view(&s, c).to_string().contains("Signal"));
    write(&mut s, b, join(board, y));
    write(
        &mut s,
        b,
        Arrange {
            board,
            layout: Layout::Grid,
        },
    );
    reject(&mut s, b, Publish { board }, Unavailable);
    write(&mut s, a, Publish { board });
    reject(
        &mut s,
        b,
        Shot {
            board,
            source: Some(x),
        },
        Unavailable,
    );
    reject(
        &mut s,
        a,
        Shot {
            board,
            source: Some(y),
        },
        Unavailable,
    );
    reject(
        &mut s,
        c,
        Invite {
            board,
            recipient: b,
        },
        Unavailable,
    );
    reject(
        &mut s,
        b,
        Invite {
            board,
            recipient: a,
        },
        Unavailable,
    );
    reject(
        &mut s,
        a,
        Arrange {
            board,
            layout: Layout::Column,
        },
        Unavailable,
    );
}

#[test]
fn same_pixels_cannot_be_published_twice_even_with_different_titles() {
    let (_t, mut s, [a, b, ..]) = setup(13603);
    let x = draw(&mut s, a, 0);
    reject(&mut s, a, drawing(0), Duplicate);
    let y = draw(&mut s, b, 0);
    let board = write(&mut s, a, make(x, None));
    write(&mut s, a, Publish { board });
    let second = write(&mut s, b, make(y, None));
    reject(&mut s, b, Publish { board: second }, Duplicate);
    assert_eq!(observer(&s)["cases"].as_array().unwrap().len(), 1);
}

#[test]
fn drawer_is_not_a_grant_and_missing_dependencies_are_not_fake_sources() {
    let (_t, mut s, [a, b, ..]) = setup(13604);
    for src in [
        Source::Tile { id: 1 },
        Source::Work { id: 11 },
        Source::Document { id: 1, version: 1 },
        Source::Page {
            site: 1,
            id: 1,
            version: 1,
        },
    ] {
        reject(&mut s, a, make(src, None), Unavailable);
    }
    for pixels in ["".into(), "2".repeat(36), "12345".repeat(9), "🪡".repeat(9)] {
        reject(
            &mut s,
            a,
            Draw {
                title: "Tile".into(),
                pixels,
            },
            Invalid,
        );
    }
    let _x = draw(&mut s, a, 1);
    assert!(observer(&s).get("materials").is_none());
    assert_eq!(view(&s, b)["materials"], serde_json::json!([]));
    assert!(
        serde_json::from_str::<Action>(r#"{"kind":"draw","author":555,"title":"x","pixels":"x"}"#)
            .is_err()
    );
}

#[test]
fn cannot_reuse_actor_world_or_stale_revision() {
    let (t, mut s, [a, b, ..]) = setup(13605);
    let mut old = open(&t);
    let q = request(&s, a, drawing(0));
    for access in [
        god(b),
        Access::Observer(SCOPE),
        Access::Off,
        Access::God {
            world_id: "other",
            actor: a,
        },
    ] {
        assert!(!s.creative_command(access, q.clone()).unwrap().accepted)
    }
    write(&mut s, a, drawing(0));
    assert_eq!(
        old.creative_command(god(a), q.clone()).unwrap().reason,
        Stale
    );
    assert!(old.creative_view(god(a), false).is_err());
    assert!(s.creative_view(Access::Observer("other"), false).is_err());
    let mut replay = open(&t);
    assert_eq!(
        replay.creative_command(god(a), q.clone()).unwrap().reason,
        Replayed
    );
    let mut changed = q;
    changed.action = drawing(1);
    assert_eq!(
        replay
            .creative_command(god(a), changed.clone())
            .unwrap()
            .reason,
        Conflict
    );
    changed.request_id = "different".into();
    assert_eq!(
        replay.creative_command(god(a), changed).unwrap().reason,
        Stale
    );
}

#[test]
fn invitations_belong_to_participants_and_are_not_auto_orders() {
    let (t, mut s, [a, b, c, d]) = setup(13606);
    let board = joint(&mut s, a, b);
    let invitation = write(
        &mut s,
        c,
        Invite {
            board,
            recipient: a,
        },
    );
    reject(
        &mut s,
        c,
        Invite {
            board,
            recipient: a,
        },
        Duplicate,
    );
    reject(
        &mut s,
        b,
        Answer {
            invitation,
            accept: true,
        },
        Unavailable,
    );
    reject(&mut s, d, Cancel { invitation }, Unavailable);
    write(&mut s, c, Cancel { invitation });
    reject(
        &mut s,
        a,
        Answer {
            invitation,
            accept: true,
        },
        Unavailable,
    );
    let invitation = write(
        &mut s,
        d,
        Invite {
            board,
            recipient: a,
        },
    );
    write(
        &mut s,
        a,
        Answer {
            invitation,
            accept: true,
        },
    );
    assert_eq!(view(&open(&t), d)["letters"][0]["status"], "interested");
    assert!(!observer(&s).to_string().contains("interested"));
}

#[test]
fn retired_draft_can_be_rebuilt_but_never_reuses_a_case_id() {
    let (_t, mut s, [a, b, c, ..]) = setup(13607);
    let x = draw(&mut s, a, 0);
    let board = write(&mut s, a, make(x, Some(b)));
    reject(&mut s, c, Withdraw { board }, Unavailable);
    write(&mut s, b, Withdraw { board });
    let next = write(&mut s, a, make(x, None));
    assert_ne!(board, next);
    let extra = draw(&mut s, a, 2);
    write(
        &mut s,
        a,
        Add {
            board: next,
            source: extra,
        },
    );
    reject(
        &mut s,
        a,
        Add {
            board: next,
            source: extra,
        },
        Duplicate,
    );
    write(&mut s, a, Publish { board: next });
    assert_eq!(
        observer(&s)["cases"][0]["blocks"].as_array().unwrap().len(),
        2
    );
}

#[test]
fn changed_author_is_caught_on_both_replay_paths() {
    let (t, mut s, [a, b, ..]) = setup(13608);
    let x = draw(&mut s, a, 1);
    let board = write(&mut s, a, make(x, None));
    drop(s);
    let db = Connection::open(t.db()).unwrap();
    db.execute(
        "UPDATE events SET payload=json_set(payload,'$.record.request.actor',?1) WHERE seq=?2",
        rusqlite::params![b, board],
    )
    .unwrap();
    drop(db);
    assert!(Sim::open_saved(&t.db(), pack(), brain()).is_err());
    assert!(Sim::open(&t.db(), pack(), brain()).is_err());
}

#[test]
fn no_write_survives_failed_insert() {
    let (t, mut s, [a, ..]) = setup(13609);
    let cn = Connection::open(t.db()).unwrap();
    cn.execute_batch("CREATE TRIGGER break136 BEFORE INSERT ON events WHEN NEW.kind='creative_v1' BEGIN SELECT RAISE(ABORT,'test'); END;").unwrap();
    let before = s.world.digest();
    let q = request(&s, a, drawing(0));
    assert!(s.creative_command(god(a), q).is_err());
    assert_eq!(before, s.world.digest());
    assert_eq!(before, open(&t).world.digest());
    cn.execute_batch("DROP TRIGGER break136").unwrap();
    write(&mut s, a, drawing(0));
}

#[test]
fn native_work_must_be_finished_and_uses_the_real_resident_id() {
    use aiworld_core::events::Event;
    use aiworld_core::model::Primitive;
    let (t, mut s, [a, b, ..]) = setup(13610);
    let now = s.world.now;
    let decided = s
        .act_now(
            a,
            "Paint a harbour",
            vec![Primitive::CreateWork {
                work: "painting".into(),
                title: "Blue quay".into(),
            }],
            now,
        )
        .unwrap();
    assert!(decided[0].ok, "{:?}", decided[0]);
    let id = s.world.residents[&a].works.last().unwrap().id;
    let material = Source::Work { id };
    reject(&mut s, a, make(material, None), Unavailable);
    s.run_until(now.plus_days(32)).unwrap();
    let mut s = open(&t);
    assert!(
        s.store
            .load_events()
            .unwrap()
            .iter()
            .any(|(_, e)| matches!(e,
        Event::WorkMonthly{id:who,work,finished_quality:Some(_),..} if *who==a && *work==id))
    );
    let board = write(&mut s, a, make(material, None));
    write(&mut s, a, Publish { board });
    write(
        &mut s,
        b,
        Invite {
            board,
            recipient: a,
        },
    );
    let check = open(&t);
    let image = &observer(&check)["cases"][0]["blocks"][0];
    assert_eq!(image["title"], "Blue quay");
    assert_eq!(image["author"], a);
    assert_eq!(view(&check, a)["letters"][0]["from"], b);
    println!(
        "{}",
        serde_json::json!({"seed":13610,"artist":a,"work":id,"client":b,
        "published_at":check.world.residents[&a].works[0].published,
        "creation_minutes":decided[0].minutes,"board":board,"invitation":check.world.journal_revision})
    );
}
