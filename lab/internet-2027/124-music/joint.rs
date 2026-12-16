#[path = "../../lab/internet-2027/124-music/fixtures.rs"]
#[allow(dead_code)]
mod fixtures;
use aiworld_core::{
    library as lib,
    music::{Action, Document, End, Reason, Service},
    sim::Sim,
};
use fixtures::*;

fn library(s: &mut Sim, actor: u32, action: lib::Action) -> lib::Outcome {
    let incoming = lib::Request {
        world_id: WORLD.into(),
        request_id: format!("lib-{}", s.world.journal_revision),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        actor,
        action,
    };
    let got = s
        .library_command(
            lib::Access::Player {
                world_id: WORLD,
                actor,
            },
            incoming,
        )
        .unwrap();
    assert!(got.accepted, "{got:?}");
    got
}

fn attachment(t: &lib::Target) -> Action {
    Action::Release {
        service: Service::Spotify,
        album: Some(2),
        song: 1,
        document: Some(Document {
            world_id: t.world_id.clone(),
            kind: "document".into(),
            id: t.id,
            version: t.version,
        }),
    }
}

#[test]
fn descriptor_acl_not_a_song_file() {
    let dir = Temp::new();
    let db = dir.0.join("authorized.db");
    let mut s = make(&db, 12432);
    let save = |actor, permit, sim: &mut Sim| {
        library(
            sim,
            actor,
            lib::Action::Save {
                previous: None,
                title: sim.world.residents[&actor].works[0].title.clone(),
                note: "Непубличный комментарий".into(),
                permit,
                item: lib::Item::Description { work_id: Some(1) },
            },
        )
        .result
        .unwrap()
    };

    let private = save(1, lib::Permit::Private, &mut s);
    let other = save(8, lib::Permit::Reuse, &mut s);
    let read_only = save(1, lib::Permit::View, &mut s);
    let melody = library(
        &mut s,
        1,
        lib::Action::Save {
            previous: None,
            title: "Проба из восьми нот".into(),
            note: "".into(),
            permit: lib::Permit::Reuse,
            item: lib::Item::Melody {
                notes: "12435742".into(),
            },
        },
    )
    .result
    .unwrap();
    let doc = save(1, lib::Permit::Reuse, &mut s);
    s.read_library(lib::Access::Observer(WORLD), |shelf| {
        assert!(shelf.media(&doc).is_none());
        assert_eq!(shelf.media(&melody).unwrap().bytes.len(), 8044);
        assert!(shelf.article(&read_only).is_none());
        assert!(shelf.article(&private).is_none());
        assert_eq!(shelf.article(&doc).unwrap().work_id, Some(1));
    })
    .unwrap();
    let mut stale = doc.clone();
    stale.version += 1;
    let mut crossed = doc.clone();
    crossed.world_id = "elsewhere".into();
    for target in [private, other, read_only, melody, stale, crossed] {
        assert_eq!(
            command(&mut s, 1, attachment(&target)).reason,
            Reason::Unavailable
        );
    }
    let release = accept(&mut s, 1, attachment(&doc));
    let playlist = accept(&mut s, 7, list(release, true));
    let a = accept(&mut s, 2, begin(release, Some(playlist), 3));
    advance(&mut s, 3);
    assert_eq!(end(&command(&mut s, 2, close(a))), End::Complete);
    drop(s);
    let mut s = open(&db);
    let v = view(&s, Service::Spotify);
    assert_eq!(v["releases"][0]["service_listeners"], 1);
    assert_eq!(v["releases"][0]["media"], "description_only");
    assert!(!v.to_string().contains("Непубличный комментарий"));
    let second = accept(&mut s, 3, begin(release, None, 3));
    advance(&mut s, 1);
    library(
        &mut s,
        1,
        lib::Action::Access {
            target: doc.clone(),
            permit: lib::Permit::Private,
        },
    );
    library(
        &mut s,
        1,
        lib::Action::Access {
            target: doc.clone(),
            permit: lib::Permit::Reuse,
        },
    );
    advance(&mut s, 2);
    let interrupted = command(&mut s, 3, close(second));
    assert_eq!(end(&interrupted), End::Unavailable);
    assert_eq!((interrupted.cost_minutes, interrupted.amount_minor), (1, 0));
    let second = accept(&mut s, 3, begin(release, None, 3));
    let withdrawn = library(
        &mut s,
        1,
        lib::Action::Withdraw {
            target: doc.clone(),
        },
    )
    .event_refs[0];
    advance(&mut s, 3);
    let denied = command(&mut s, 3, close(second));
    assert_eq!(end(&denied), End::Unavailable);
    assert_eq!(denied.amount_minor, 0);
    drop(s);
    let mut s = open(&db);
    let v = view(&s, Service::Spotify);
    assert_eq!(v["releases"].as_array().unwrap().len(), 0);
    assert_eq!(v["playlists"].as_array().unwrap().len(), 0);
    assert_eq!(
        command(&mut s, 2, begin(release, Some(playlist), 3)).reason,
        Reason::Unavailable
    );
    println!(
        "JOINT124 seed=12432 source={} release={release} playlist={playlist} paid_start={a} revoke={withdrawn} denied_after_restart=true",
        doc.id
    );
}
