//! Copied only into the isolated compatibility checkout by join93.py.
use aiworld_core::{
    history::digital::{self as d, AppRef, Kind, Payload, TargetKind},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    sources::{self as p, Access, Choice, Operation, Origin},
};
use anyhow::{Result, ensure};
use std::path::Path;
const WORLD: &str = "sim-112-93";
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn main() -> Result<()> {
    let db = std::env::args().nth(1).expect("new synthetic db path");
    let db = Path::new(&db);
    let mut s = Sim::create(db, pack()?, 112093, 32, brain())?;
    let host = d::Admission {
        active_world: WORLD,
        actor: 1,
        app_id: 1,
        version: 1,
        allowed: true,
        free_minutes: 90,
    };
    let mut post = None;
    for (id, kind, payload) in [
        (
            "install",
            Kind::Install,
            Payload::Install { installed: true },
        ),
        (
            "permission",
            Kind::Permission,
            Payload::Permission { allowed: true },
        ),
        (
            "publish",
            Kind::Publish,
            Payload::Publish {
                text: "Игра: мастерская №20 принимает заявки.".into(),
                topic: "мастерская".into(),
            },
        ),
    ] {
        let snap = s.digital_snapshot(WORLD);
        ensure!(snap.revision == s.world.sources.revision());
        let c = d::Command {
            actor: 1,
            world_id: WORLD.into(),
            request_id: id.into(),
            expected_revision: snap.revision,
            expected_minute: snap.now_minute,
            kind,
            payload,
            target: AppRef {
                kind: TargetKind::App,
                world_id: WORLD.into(),
                id: 1,
                version: 1,
            },
        };
        let a = s.confirm_digital(&host, c.clone())?;
        ensure!(a.accepted && s.confirm_digital(&host, c)? == a);
        if let Some(id) = a.post_id {
            post = Some(id)
        }
        s.run_until(s.world.now.plus_minutes(a.cost_minutes))?;
    }
    let proof = s.digital_evidence(WORLD, 1, "publish")?.unwrap();
    let r = s.own_publication(WORLD, 1, post.unwrap()).unwrap();
    ensure!(
        r.source_seq == proof.seq
            && Some(r.id) == proof.result.post_id
            && r.at_minute == proof.at_minute
    );
    let reader = Access {
        active_world: WORLD,
        actor: 2,
        public: &|_| true,
    };
    for (id, actor, payload) in [
        (
            "attribute",
            1,
            Operation::Attribute {
                origin: Origin::Primary {
                    subject: 20,
                    supports: true,
                },
            },
        ),
        ("read", 2, Operation::Read),
        ("choose", 2, Operation::Decide),
    ] {
        let c = p::Command {
            world_id: WORLD.into(),
            actor,
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            request_id: id.into(),
            target: r.clone(),
            payload,
        };
        let admission = p::Admission {
            viewer: Access {
                active_world: WORLD,
                actor,
                public: &|_| true,
            },
            approves: &|_| true,
            free_minutes: 10,
        };
        let a = s.confirm_source(&admission, c.clone())?;
        ensure!(a.accepted && s.confirm_source(&admission, c)? == a);
        println!("{id}: {}", serde_json::to_string(&a)?);
        s.run_until(s.world.now.plus_minutes(a.cost_minutes))?;
    }
    let digest = s.world.digest();
    drop(s);
    let s = Sim::open_saved(db, pack()?, brain())?;
    ensure!(s.world.digest() == digest && s.world.residents[&2].following.contains(&20));
    ensure!(s.world.sources.revision() == s.world.journal_revision);
    ensure!(s.source_opinion(&reader, &r).unwrap().choice == Choice::Follow);
    ensure!(s.digital_evidence(WORLD, 1, "publish")?.unwrap() == proof);
    println!(
        "reopened: seq={} digest={digest:016x} post={}",
        s.world.journal_revision,
        serde_json::to_string(&r)?
    );
    Ok(())
}
