//! Full public APIs of the pinned manual product and media modules in
//! a disposable host. No copied message, article or permission.
use aiworld_core::{
    founders as f, games as g, library as l,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use anyhow::Result;
use std::path::Path;
const WORLD: &str = "copy-128";
const TITLE: &str = "Три огня отлива";

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn product(s: &mut Sim, id: u32, command: f::Command) -> Result<()> {
    let n = s.world.founders.revision();
    let q = f::Request {
        world_id: WORLD.into(),
        expected_revision: n,
        request_id: format!("app-{n}"),
        actor_account_id: None,
        target_kind: "app".into(),
        target_id: f::FIRST,
        command,
    };
    let r = s.product_change(id, q)?;
    assert!(r.accepted, "{r:?}");
    Ok(())
}
fn doc(s: &mut Sim, action: l::Action) -> Result<l::Outcome> {
    let q = l::Request {
        world_id: WORLD.into(),
        actor: 1,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        request_id: format!("manual-{}", s.world.journal_revision),
        action,
    };
    let r = s.library_command(
        l::Access::Player {
            world_id: WORLD,
            actor: 1,
        },
        q,
    )?;
    assert!(r.accepted, "{r:?}");
    Ok(r)
}
fn linked(s: &Sim, t: &l::Target) -> Result<serde_json::Value> {
    s.game_page_with(g::Access::Observe(WORLD), 1, 1, |r| {
        if r.version != 1 {
            return None;
        }
        let c = s.checked_product(r.world_id, None, f::FIRST).ok()??;
        let d = s
            .read_library(l::Access::Observer(r.world_id), |v| v.article(t))
            .ok()??;
        if c.card.status != f::Status::Live
            || c.card.owner_kind != "resident"
            || c.card.owner_id != r.author
            || c.card.rules.audience != f::Audience::Public
            || !c.card.capabilities.contains(&f::Feature::ShortText)
            || d.author != r.author
            || d.work_id != Some(r.work)
        {
            return None;
        }
        Some((c.card.app_id, d.source_seq))
    })
}

#[test]
fn live_club_current_public_manual_and_revocation() -> Result<()> {
    use f::Command::*;
    let db = std::env::temp_dir().join(format!("joint128-{}.db", std::process::id()));
    let mut s = Sim::create(&db, pack(), 12801, 8, brain())?;
    s.configure_founders(Some((WORLD, f::Policy::Manual)))?;
    let created = s.act_now(
        1,
        "Три огня отлива",
        vec![Primitive::CreateWork {
            work: "game".into(),
            title: TITLE.into(),
        }],
        s.world.now,
    )?;
    assert!(created[0].ok);
    for _ in 0..9 {
        s.run_until(s.world.now.next_monthly(1, 0))?;
    }
    s.god(
        vec![1, 3],
        vec![GodOp::SetCash { uah: 500000. }],
        "№128: оплачиваемая разработка клуба",
    )?;
    let q = g::Request {
        world_id: WORLD.into(),
        request_id: "publish".into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        author: 1,
        actor: 1,
        work: 1,
        version: 0,
        command: g::Command::Publish {
            price_minor: 12345,
            tutorial: g::Board([3, 3, 0]),
            puzzle: g::Board([3, 2, 2]),
            jammed: Some(2),
        },
    };
    assert_eq!(
        s.game_command(
            g::Access::Player {
                actor: 1,
                world_id: WORLD
            },
            q
        )?["accepted"],
        true
    );
    let target = doc(
        &mut s,
        l::Action::Save {
            previous: None,
            title: TITLE.into(),
            note: "Совмести три сигнала".into(),
            permit: l::Permit::Reuse,
            item: l::Item::Description { work_id: Some(1) },
        },
    )?
    .result
    .unwrap();
    product(
        &mut s,
        1,
        Found(f::Spec {
            name: "Смотрители маяка".into(),
            purpose: "Обсуждение уровней".into(),
            rules: f::Rules {
                audience: f::Audience::Public,
                capabilities: [f::Feature::ShortText].into(),
                lifetime_minutes: None,
            },
            business_id: None,
        }),
    )?;
    product(&mut s, 3, Join)?;
    for _ in 0..2 {
        s.run_until(s.world.now.plus_days(1))?;
        product(&mut s, 1, Contribute)?;
    }
    product(
        &mut s,
        3,
        Write {
            text: "Тестируем переключатели".into(),
            parent_id: None,
        },
    )?;
    assert!(linked(&s, &target)?["page"]["manual_seq"].is_null());
    for _ in 0..6 {
        s.run_until(s.world.now.next_monthly(1, 0))?;
    }
    s.god(
        vec![1, 3],
        vec![GodOp::SetCash { uah: 5000. }],
        "№128: бюджет выпуска и тестовой покупки",
    )?;
    product(&mut s, 1, Release)?;
    let page = linked(&s, &target)?;
    assert_eq!(page["page"]["community_app_id"], f::FIRST);
    assert_eq!(page["page"]["manual_seq"], target.id);
    assert!(!page.to_string().contains("Совмести три сигнала"));
    product(&mut s, 1, Pause)?;
    assert!(linked(&s, &target)?["page"]["manual_seq"].is_null());
    product(&mut s, 1, Resume)?;
    assert_eq!(linked(&s, &target)?["page"]["manual_seq"], target.id);
    let q = g::Request {
        world_id: WORLD.into(),
        request_id: "buy".into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        author: 1,
        actor: 3,
        work: 1,
        version: 1,
        command: g::Command::Buy {
            quoted_minor: 12345,
        },
    };
    let access = g::Access::Player {
        actor: 3,
        world_id: WORLD,
    };
    assert_eq!(s.game_command(access, q.clone())?["amount_minor"], 12345);
    doc(
        &mut s,
        l::Action::Access {
            target: target.clone(),
            permit: l::Permit::Private,
        },
    )?;
    assert!(linked(&s, &target)?["page"]["manual_seq"].is_null());
    let mut fresh = Sim::open_saved(&db, pack(), brain())?;
    fresh.configure_founders(Some((WORLD, f::Policy::Manual)))?;
    assert_eq!(s.world.journal_revision, fresh.world.journal_revision);
    assert_eq!(fresh.game_command(access, q)?["reason"], "replayed");
    let closed = linked(&fresh, &target)?;
    assert!(closed["page"]["community_app_id"].is_null());
    assert_eq!(closed["page"]["store"]["buyers"], 1);
    println!(
        "game={} club={} manual={} revision={} buyers=1 second_charge=0 paused=hidden private=hidden",
        page["page"]["id"],
        f::FIRST,
        target.id,
        fresh.world.journal_revision
    );
    drop(s);
    drop(fresh);
    std::fs::remove_file(db)?;
    Ok(())
}
