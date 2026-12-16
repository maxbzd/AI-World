// Included only by joint.py in a disposable work tree with the real PR modules.
include!("wiki110.rs");
use aiworld_core::{builder as b, library as lib};
fn make_page(s: &mut Sim, actor: u32, target: Option<u64>, action: b::Action) -> i64 {
    let world_id = "trial";
    let request = b::Request {
        actor,
        world_id: world_id.into(),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        request_id: format!("page-{}", s.world.journal_revision),
        target,
        action,
    };
    let result = s
        .builder_command(
            b::Access::Enabled {
                world_id,
                actor: Some(actor),
            },
            request,
        )
        .unwrap();
    assert!(result.accepted, "{result:?}");
    result.page_id.unwrap() as i64
}
fn make_doc(s: &mut Sim, actor: u32, action: lib::Action) -> Option<lib::Target> {
    let world_id = "trial";
    let request = lib::Request {
        actor,
        world_id: world_id.into(),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        request_id: format!("lib-{}", s.world.journal_revision),
        action,
    };
    let result = s
        .library_command(lib::Access::Player { world_id, actor }, request)
        .unwrap();
    assert!(result.accepted, "{result:?}");
    result.result
}
#[test]
fn joint_102_105_projection_and_historical_revocation() {
    let (db, mut s) = Game::start("joint");
    let [author, other, editor, ..] = people(&s)[..] else {
        panic!()
    };
    let id = make_page(
        &mut s,
        author,
        None,
        b::Action::Create {
            site_id: None,
            route: "/paper".into(),
            content: b::Content {
                title: "Новости".into(),
                blocks: vec![b::Block::Text {
                    text: "Первое расписание".into(),
                }],
            },
        },
    );
    let page = Source {
        kind: Kind::Page,
        id,
        version: 1,
        site_id: Some(id),
    };
    assert_eq!(
        act(&mut s, editor, Action::Inspect { source: page }).reason,
        Reason::NoSource
    );
    make_page(&mut s, author, Some(id as u64), b::Action::Publish);
    let disclosure = |allow: bool| {
        serde_json::from_value::<b::Action>(
            json!({"kind":"disclose_owner","payload":{"allow":allow}}),
        )
        .expect("the requested #102 revision must support explicit disclosure")
    };
    if CONSENT {
        assert_eq!(
            act(&mut s, editor, Action::Inspect { source: page }).reason,
            Reason::NoSource
        );
        make_page(&mut s, author, Some(id as u64), disclosure(true));
    }
    for bad in [
        Source { version: 2, ..page },
        Source {
            site_id: Some(id + 1),
            ..page
        },
    ] {
        assert_eq!(
            act(&mut s, editor, Action::Inspect { source: bad }).reason,
            Reason::NoSource
        );
    }
    yes(&mut s, editor, Action::Inspect { source: page });
    let doc = make_doc(
        &mut s,
        other,
        lib::Action::Save {
            previous: None,
            title: "Уточнение".into(),
            note: "Подтверждённое время".into(),
            permit: lib::Permit::Private,
            item: lib::Item::Description { work_id: None },
        },
    )
    .unwrap();
    let source = Source {
        kind: Kind::Document,
        id: doc.id,
        version: doc.version,
        site_id: None,
    };
    for permit in [lib::Permit::Private, lib::Permit::View] {
        if permit == lib::Permit::View {
            make_doc(
                &mut s,
                other,
                lib::Action::Access {
                    target: doc.clone(),
                    permit,
                },
            );
        }
        assert_eq!(
            act(&mut s, editor, Action::Inspect { source }).reason,
            Reason::NoSource
        );
    }
    make_doc(
        &mut s,
        other,
        lib::Action::Access {
            target: doc.clone(),
            permit: lib::Permit::Reuse,
        },
    );
    yes(&mut s, editor, Action::Inspect { source });
    let article = yes(&mut s, editor, write(None, "Время встреч", &[page, source]));
    let reopened = db.saved();
    let details = view(&reopened, Access::Observe("trial"), Some(article));
    assert_eq!(details["page"]["versions"][0]["roots"], 2);
    assert!(details.to_string().contains("Первое расписание"));
    assert!(details.to_string().contains("Подтверждённое время"));
    assert!(view(&reopened, Access::Observe("copy"), Some(article))["page"].is_null());
    make_doc(
        &mut s,
        other,
        lib::Action::Access {
            target: doc.clone(),
            permit: lib::Permit::Private,
        },
    );
    assert!(view(&db.saved(), god(editor), Some(article))["page"].is_null());
    make_doc(
        &mut s,
        other,
        lib::Action::Access {
            target: doc,
            permit: lib::Permit::Reuse,
        },
    );
    assert!(!view(&s, god(editor), Some(article))["page"].is_null());
    if CONSENT {
        make_page(&mut s, author, Some(id as u64), disclosure(false));
        let hidden = view(&db.saved(), god(editor), Some(article));
        assert!(hidden["page"].is_null());
        assert!(!hidden.to_string().contains("Первое расписание"));
        make_page(&mut s, author, Some(id as u64), disclosure(true));
        assert!(!view(&db.saved(), god(editor), Some(article))["page"].is_null());
        make_page(
            &mut s,
            author,
            Some(id as u64),
            b::Action::Collaborate {
                editor: other,
                allow: true,
            },
        );
        make_page(
            &mut s,
            other,
            Some(id as u64),
            b::Action::Save {
                content: b::Content {
                    title: "Иной составитель".into(),
                    blocks: vec![b::Block::Text {
                        text: "Поздний выпуск".into(),
                    }],
                },
            },
        );
        make_page(&mut s, author, Some(id as u64), b::Action::Publish);
        assert_eq!(
            act(
                &mut s,
                editor,
                Action::Inspect {
                    source: Source { version: 2, ..page }
                }
            )
            .reason,
            Reason::NoSource
        );
        assert!(!view(&db.saved(), god(editor), Some(article))["page"].is_null());
        println!(
            "Explicit v1 author grant and revocation verified; no disclosure for v2 co-author."
        );
    }
    make_page(&mut s, author, Some(id as u64), b::Action::Withdraw);
    let after = view(&db.saved(), god(editor), Some(article));
    assert!(!after.to_string().contains("Первое расписание"));
    assert_eq!(after["pages"], json!([]));
    assert!(after["page"].is_null());
    println!(
        "102 page {id} + 105 document {} -> 110 article {article}; denied draft, site, future, private and view-only. Revoked both.",
        source.id
    );
}
