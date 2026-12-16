//! Independent rehearsal of the #107 handoff on authorized public pages.
use aiworld_core::{
    builder as b, forms as f,
    history::digital as d,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use serde_json::json;
use std::path::{Path, PathBuf};
const W: &str = "joint104";
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn publish(s: &mut Sim, actor: u32, target: Option<u64>, action: b::Action) -> u64 {
    let h = s.digital_snapshot(W);
    let c = b::Request {
        world_id: W.into(),
        actor,
        target,
        expected_revision: h.revision,
        expected_minute: h.now_minute,
        request_id: format!("page:{}", h.revision),
        action,
    };
    let out = s
        .builder_command(
            b::Access::Enabled {
                world_id: W,
                actor: Some(actor),
            },
            c,
        )
        .unwrap();
    assert!(out.accepted, "{:?}", out.reason);
    out.page_id.unwrap()
}
fn form(s: &mut Sim, actor: u32, intent: f::Intent, why: f::Reason) -> i64 {
    let h = s.digital_snapshot(W);
    let c = f::Command {
        world_id: W.into(),
        actor,
        intent,
        expected_revision: h.revision,
        expected_minute: h.now_minute,
        request_id: format!("forms:{}", h.revision),
    };
    let out = s
        .forms_command(
            f::Access::Session {
                world_id: W,
                actor: Some(actor),
            },
            c,
        )
        .unwrap();
    assert_eq!(out.reason, why);
    assert_eq!(out.amount_minor, 0);
    out.revision
}
fn desk(s: &Sim, actor: Option<u32>) -> f::View {
    s.forms_view(
        f::Access::Session { world_id: W, actor },
        f::Filter::default(),
    )
    .unwrap()
}
fn content(price: i64) -> b::Content {
    b::Content {
        title: "Свободная мастерская".into(),
        blocks: vec![
            b::Block::Schedule {
                title: "Урок".into(),
                start_minute: 2800,
                duration_minutes: 45,
            },
            b::Block::Product {
                title: "Участие".into(),
                amount_minor: price,
            },
        ],
    }
}
fn terms(s: &Sim, id: u64, price: i64) -> f::Terms {
    let published = s
        .read_builder(
            b::Access::Enabled {
                world_id: W,
                actor: None,
            },
            |dir| {
                dir.open(&b::PageRef {
                    world_id: W.into(),
                    site_id: id,
                    page_id: id,
                    version: None,
                })
            },
        )
        .unwrap()
        .unwrap();
    let card = published.page;
    f::Terms {
        title: card.title,
        source: Some(f::Target {
            world_id: W.into(),
            owner_id: card.owner_id,
            site_id: id,
            page_id: id,
            version: card.key.version.unwrap(),
            published_seq: published.published_seq,
        }),
        service: f::Service::Booking {
            start_minute: 2800,
            duration_minutes: 45,
        },
        unit_minor: price,
    }
}
fn main() -> anyhow::Result<()> {
    let db = PathBuf::from(std::env::args().nth(1).expect("new temporary .db path"));
    let seed = std::env::args().nth(2).unwrap().parse()?;
    let mut s = Sim::create(&db, pack(), seed, 16, brain())?;
    assert!(s.world.businesses.is_empty());
    let ids: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.age(s.world.now) >= 18 && !r.real && r.cash_minor > 12346)
        .map(|r| r.id)
        .take(3)
        .collect();
    let (owner, a, b) = (ids[0], ids[1], ids[2]);
    let h = s.digital_snapshot(W);
    let install = d::Command {
        actor: a,
        world_id: W.into(),
        expected_revision: h.revision,
        expected_minute: h.now_minute,
        request_id: "history:install".into(),
        kind: d::Kind::Install,
        payload: d::Payload::Install { installed: true },
        target: d::AppRef {
            world_id: W.into(),
            kind: d::TargetKind::App,
            id: 1,
            version: 1,
        },
    };
    let result = s.confirm_digital(
        &d::Admission {
            active_world: W,
            actor: a,
            app_id: 1,
            version: 1,
            allowed: true,
            free_minutes: 0,
        },
        install,
    )?;
    assert!(result.accepted);
    let id = publish(
        &mut s,
        owner,
        None,
        b::Action::Create {
            site_id: None,
            route: "/club".into(),
            content: content(12345),
        },
    );
    publish(&mut s, owner, Some(id), b::Action::Publish);
    let old = terms(&s, id, 12345);
    form(
        &mut s,
        owner,
        f::Intent::Publish {
            previous: None,
            terms: old.clone(),
        },
        f::Reason::Applied,
    );
    let mut application = old;
    application.service = f::Service::Application {};
    application.unit_minor = 0;
    form(
        &mut s,
        owner,
        f::Intent::Publish {
            previous: None,
            terms: application,
        },
        f::Reason::Applied,
    );
    let view = desk(&s, None);
    let stale = view.pages[0].page.target.clone();
    let app = view.pages[1].page.target.clone();
    let application_seq = form(
        &mut s,
        a,
        f::Intent::Submit {
            target: app,
            answer: f::Answer::Application {
                role: f::Role::Volunteer,
            },
            total_minor: 0,
        },
        f::Reason::Applied,
    );
    publish(
        &mut s,
        owner,
        Some(id),
        b::Action::Save {
            content: content(12346),
        },
    );
    assert_eq!(desk(&s, None).pages.len(), 2);
    publish(&mut s, owner, Some(id), b::Action::Publish);
    assert!(desk(&s, None).pages.is_empty());
    form(
        &mut s,
        a,
        f::Intent::Submit {
            target: stale.clone(),
            answer: f::Answer::Booking {},
            total_minor: 12345,
        },
        f::Reason::Unavailable,
    );
    let wrong = terms(&s, id, 12345);
    form(
        &mut s,
        owner,
        f::Intent::Publish {
            previous: Some(stale.clone()),
            terms: wrong,
        },
        f::Reason::Unavailable,
    );
    let fresh = terms(&s, id, 12346);
    form(
        &mut s,
        owner,
        f::Intent::Publish {
            previous: Some(stale),
            terms: fresh,
        },
        f::Reason::Applied,
    );
    let target = desk(&s, None).pages[0].page.target.clone();
    let take = || f::Intent::Submit {
        target: target.clone(),
        answer: f::Answer::Booking {},
        total_minor: 12346,
    };
    let booking_seq = form(&mut s, a, take(), f::Reason::Applied);
    form(&mut s, b, take(), f::Reason::Busy);
    publish(&mut s, owner, Some(id), b::Action::Withdraw);
    assert!(desk(&s, None).pages.is_empty());
    form(&mut s, b, take(), f::Reason::Unavailable);
    let digest = s.world.digest();
    drop(s);
    let mut s = Sim::open_saved(&db, pack(), brain())?;
    assert_eq!(s.world.digest(), digest);
    assert!(s.digital_evidence(W, a, "history:install")?.is_some());
    assert!(desk(&s, None).pages.is_empty() && desk(&s, Some(b)).entries.is_empty());
    assert_eq!(desk(&s, Some(owner)).entries.len(), 2);
    let cancel = form(
        &mut s,
        a,
        f::Intent::Cancel {
            target,
            submission_id: booking_seq,
        },
        f::Reason::Applied,
    );
    let after = Sim::open_saved(&db, pack(), brain())?;
    let retained = desk(&after, Some(owner));
    assert_eq!(retained.entries.len(), 1);
    assert_eq!(retained.entries[0].submission_id, application_seq);
    assert_eq!(after.world.digest(), s.world.digest());
    println!(
        "{}",
        json!({"seed":seed,"ids":ids,"history":result.event_refs,"builder":id,"application":application_seq,
        "booking":booking_seq,"cancel":cancel,"revision":retained.revision,"digest":format!("{:016x}",after.world.digest())})
    );
    Ok(())
}
