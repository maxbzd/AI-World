// Compiled only by join.py in an isolated tree, never by the standalone game.
include!("../../lab/internet-2027/136-creative/common.rs");
use aiworld_core::{builder as web, library as lib};
fn page(s: &mut Sim, a: u32, target: Option<u64>, action: web::Action) -> u64 {
    let r = s.world.journal_revision;
    let result = s
        .builder_command(
            web::Access::Enabled {
                actor: Some(a),
                world_id: SCOPE,
            },
            web::Request {
                world_id: SCOPE.into(),
                request_id: format!("web-{r}"),
                actor: a,
                expected_revision: r,
                expected_minute: s.world.now.0,
                target,
                action,
            },
        )
        .unwrap();
    assert!(result.accepted, "{:?}", result.reason);
    result.page_id.unwrap()
}
fn doc(s: &mut Sim, a: u32, action: lib::Action) -> Option<lib::Target> {
    let r = s.world.journal_revision;
    let result = s
        .library_command(
            lib::Access::Player {
                world_id: SCOPE,
                actor: a,
            },
            lib::Request {
                world_id: SCOPE.into(),
                request_id: format!("lib-{r}"),
                actor: a,
                expected_revision: r,
                expected_minute: s.world.now.0,
                action,
            },
        )
        .unwrap();
    assert!(result.accepted, "{:?}", result.reason);
    result.result
}

fn live_page(s: &Sim, id: u64, version: Option<u64>) -> web::Published {
    s.read_builder(
        web::Access::Enabled {
            world_id: SCOPE,
            actor: None,
        },
        |index| {
            index.open(&web::PageRef {
                world_id: SCOPE.into(),
                site_id: id,
                page_id: id,
                version,
            })
        },
    )
    .unwrap()
    .unwrap()
}
fn live_document(s: &Sim, t: &lib::Target) -> Option<lib::Card> {
    s.read_library(lib::Access::Observer(SCOPE), |shelf| shelf.open(t))
        .unwrap()
}
fn page_content() -> web::Content {
    web::Content {
        title: "Edition".into(),
        blocks: vec![web::Block::Portfolio {
            title: "Harbour".into(),
            description: "Community pavilion".into(),
        }],
    }
}
#[test]
fn both_pins_both_authors_versions_and_revoke_on_new_worlds() {
    for seed in 13681..=13686 {
        let (t, mut s, [a, b, c, d]) = setup(seed);
        let id = page(
            &mut s,
            a,
            None,
            web::Action::Create {
                site_id: None,
                route: "/portfolio".into(),
                content: page_content(),
            },
        );
        let p = Source::Page {
            site: id,
            id,
            version: 1,
        };
        page(&mut s, a, Some(id), web::Action::Publish);
        reject(&mut s, a, make(p, None), Reason::Unavailable);
        page(
            &mut s,
            a,
            Some(id),
            web::Action::DiscloseOwner { allow: true },
        );
        reject(&mut s, b, make(p, None), Reason::Unavailable);
        reject(
            &mut s,
            a,
            make(
                Source::Page {
                    site: id,
                    id,
                    version: 2,
                },
                None,
            ),
            Reason::Unavailable,
        );
        let board = write(&mut s, a, make(p, Some(b)));
        let target = doc(
            &mut s,
            b,
            lib::Action::Save {
                title: "River".into(),
                note: "Drawing".into(),
                permit: lib::Permit::View,
                previous: None,
                item: lib::Item::Drawing {
                    pixels: "12300400".repeat(12),
                },
            },
        )
        .unwrap();
        let source = Source::Document {
            id: target.id,
            version: target.version,
        };
        reject(&mut s, b, join(board, source), Reason::Unavailable);
        doc(
            &mut s,
            b,
            lib::Action::Access {
                target: target.clone(),
                permit: lib::Permit::Reuse,
            },
        );
        reject(
            &mut s,
            a,
            Action::Add { board, source },
            Reason::Unavailable,
        );
        write(&mut s, b, join(board, source));
        write(&mut s, a, Action::Publish { board });
        write(
            &mut s,
            b,
            Action::Shot {
                board,
                source: Some(source),
            },
        );
        let invitation = write(
            &mut s,
            c,
            Action::Invite {
                board,
                recipient: a,
            },
        );
        let other = draw(&mut s, d, 3);
        let solo = write(&mut s, d, make(other, None));
        write(&mut s, d, Action::Publish { board: solo });
        let mut s = open(&t);
        let public = observer(&s);
        assert_eq!(public["cases"][0]["blocks"][0]["title"], "Harbour");
        assert_eq!(public["cases"][0]["blocks"][1]["title"], "River");
        assert_eq!(public["cases"].as_array().unwrap().len(), 2);
        assert_eq!(public["profiles"].as_object().unwrap().len(), 3);
        assert_eq!(view(&s, a)["letters"][0]["id"], invitation);
        let cut = s.world.journal_revision + 1;
        let v1 = live_page(&s, id, Some(1));
        assert_eq!(v1.author, Some(a));
        assert_eq!(v1.page.owner_id, Some(a));
        assert_eq!(
            live_document(&s, &target).unwrap().permit,
            lib::Permit::Reuse
        );
        match seed % 3 {
            0 => {
                doc(
                    &mut s,
                    b,
                    lib::Action::Access {
                        target: target.clone(),
                        permit: lib::Permit::Private,
                    },
                );
                assert!(observer(&s)["shots"].as_array().unwrap().is_empty());
                assert!(live_document(&s, &target).is_none());
                doc(
                    &mut s,
                    b,
                    lib::Action::Access {
                        target: target.clone(),
                        permit: lib::Permit::Reuse,
                    },
                );
            }
            1 => {
                page(
                    &mut s,
                    a,
                    Some(id),
                    web::Action::DiscloseOwner { allow: false },
                );
                assert!(observer(&s)["shots"].as_array().unwrap().is_empty());
                assert_eq!(live_page(&s, id, None).page.owner_id, None);
                page(
                    &mut s,
                    a,
                    Some(id),
                    web::Action::DiscloseOwner { allow: true },
                );
            }
            _ => {
                page(
                    &mut s,
                    a,
                    Some(id),
                    web::Action::Save {
                        content: web::Content {
                            title: "Another edition".into(),
                            blocks: vec![web::Block::Portfolio {
                                title: "Different coast".into(),
                                description: "Winter, not summer".into(),
                            }],
                        },
                    },
                );
                page(&mut s, a, Some(id), web::Action::Publish);
                reject(&mut s, a, make(p, None), Reason::Unavailable);
            }
        }
        let mut s = open(&t);
        // Counterfactual: just dereference the current page and current grant.
        // The two links are now accessible again, but they are NOT a fresh
        // consent to republish the old board. The latest edition can differ.
        let live = live_page(&s, id, None);
        let live_doc = live_document(&s, &target).unwrap();
        assert_eq!((live_doc.author, live_doc.permit), (b, lib::Permit::Reuse));
        assert_eq!(live.page.owner_id, Some(a));
        assert_eq!(
            live.page.key.version,
            Some(if seed % 3 == 2 { 2 } else { 1 })
        );
        assert_eq!(live.content != v1.content, seed % 3 == 2);
        assert_eq!(
            observer(&s)["profiles"],
            serde_json::json!({d.to_string():[solo]})
        );
        assert_eq!(observer(&s)["shots"], serde_json::json!([]));
        assert!(!view(&s, c).to_string().contains("River"));
        assert!(view(&s, c)["letters"].as_array().unwrap().is_empty());
        reject(
            &mut s,
            a,
            Action::Answer {
                invitation,
                accept: true,
            },
            Reason::Unavailable,
        );
        println!(
            "{}",
            serde_json::json!({"seed":seed,"owner":a,"partner":b,"client":c,"page":id,"document":source,
            "board":board,"invitation":invitation,"live_document":live_doc.permit,
            "live_page":live.page.key.version,"latest_changed":live.content!=v1.content,"source_change_start":cut,"remaining":solo,"profiles":1,"shots":0})
        );
    }
}
