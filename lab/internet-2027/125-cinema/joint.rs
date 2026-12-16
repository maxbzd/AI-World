// Only for an isolated temporary copy with #105, never compiled into #125.
include!("../../lab/internet-2027/125-cinema/fixture.rs");
use aiworld_core::library as lib;

#[test]
fn current_film_and_authorized_description_are_different_grants() {
    let (p, a, b, v) = fixture(125191);
    let mut editor = p.open(a);
    let base = window(&editor);
    let link = send(
        &mut editor,
        a,
        Action::Release {
            work_id: 1,
            minutes: 30,
            chapter: Some(Chapter {
                series_id: None,
                series_title: "Берег".into(),
                season: 1,
                episode: 1,
            }),
            service: Service::Youtube,
            window: base,
        },
    )
    .link;
    let key = editor.id().to_owned();
    let grant = lib::Access::Player {
        world_id: &key,
        actor: a,
    };
    let observe = lib::Access::Observer(&key);
    let issue = |s: &mut Sim, action: lib::Action| {
        let request = lib::Request {
            world_id: key.clone(),
            actor: a,
            expected_revision: s.world.journal_revision,
            request_id: format!("doc-{}", s.world.journal_revision),
            expected_minute: s.world.now.0,
            action,
        };
        let outcome = s.library_command(grant, request).unwrap();
        assert!(outcome.accepted);
        outcome.result
    };
    let mut s = p.sim();
    let target = issue(
        &mut s,
        lib::Action::Save {
            previous: None,
            title: "Тихий берег".into(),
            note: "Расписание премьеры".into(),
            permit: lib::Permit::Reuse,
            item: lib::Item::Description { work_id: Some(1) },
        },
    )
    .unwrap();
    assert!(editor.catalog().is_err()); // stale after another writer
    let joined = |viewer: &Session, t: &lib::Target, owner: u32| -> Option<String> {
        let c = viewer.catalog().ok()?;
        let movie = c
            .cards
            .iter()
            .find(|m| m.available && m.link == link && m.channel_owner == owner)?;
        let source = p.sim();
        source
            .read_library(observe, |shelf| {
                if shelf.revision() != c.revision || shelf.minute() != c.now.0 {
                    return None;
                }
                let card = shelf.article(t)?;
                (card.author == movie.channel_owner && card.work_id == Some(movie.work_id))
                    .then_some(card.note)
            })
            .ok()
            .flatten()
    };
    let mut viewer = p.open(v);
    assert_eq!(
        joined(&viewer, &target, a).as_deref(),
        Some("Расписание премьеры")
    );
    assert_eq!(joined(&viewer, &target, b), None);
    let mut wrong = target.clone();
    wrong.world_id = "elsewhere".into();
    assert_eq!(joined(&viewer, &wrong, a), None);
    if let Ok(path) = std::env::var("CINEMA_125_PUBLIC_CATALOG") {
        std::fs::write(
            path,
            serde_json::to_vec(&viewer.catalog().unwrap()).unwrap(),
        )
        .unwrap();
    }
    let watch = send(&mut viewer, v, start(link, 15));
    let mut s = p.sim();
    issue(
        &mut s,
        lib::Action::Withdraw {
            target: target.clone(),
        },
    );
    assert_eq!(joined(&viewer, &target, a), None);
    assert_eq!(joined(&p.open(v), &target, a), None);
    // Withdrawal of a note is not a film takedown; the screening right
    // must be withdrawn separately and checked again on confirmation.
    assert_eq!(p.open(v).catalog().unwrap().cards.len(), 1);
    send(
        &mut p.open(a),
        a,
        Action::License {
            title_id: link.title_id,
            service: link.service,
            previous: Some(link.license_seq),
            window: None,
        },
    );
    p.tick(15);
    let mut viewer = p.open(v);
    deny(
        &mut viewer,
        v,
        Action::Confirm {
            start_seq: watch.seq,
        },
    );
    assert!(viewer.catalog().unwrap().cards.is_empty());
    assert_eq!(p.sim().world.residents[&a].works[0].income_minor, 0);
}
