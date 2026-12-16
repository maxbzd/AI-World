//! Only in a temporary copy with #87, #88 and #112. Synthetic public R6 world.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    social::{reading::attention as a, trends as t, voices as v},
    sources as s,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn view(scope: &str) -> t::Access<'_> {
    t::Access {
        active_world: scope,
        can_show: &|_| true,
    }
}
fn account(id: u32, threads: bool) -> v::Account {
    v::Account {
        account_id: if threads {
            200 + id as u64
        } else {
            100 + id as u64
        },
        app_id: if threads { 2 } else { 1 },
        service: if threads {
            v::Service::Threads
        } else {
            v::Service::X
        },
    }
}
fn turn<'a>(scope: &'a str, sim: &Sim, id: u32, threads: bool) -> v::Turn<'a> {
    let p = &sim.world.residents[&id].traits;
    v::Turn {
        world_id: scope,
        request_id: if threads { "next" } else { "first" },
        expected_revision: sim.world.trends.revision() as u64,
        at_minute: sim.world.now.0,
        minutes_left: 75,
        actor: account(id, threads),
        audience: v::Audience::Public,
        recent: &[],
        character: v::Character {
            outgoing: p.extraversion,
            open: p.openness,
            kind: p.agreeableness,
            careful: p.conscientiousness,
            anxious: p.neuroticism,
        },
    }
}
fn source(
    scope: &str,
    sim: &mut Sim,
    id: u32,
    target: &s::Reference,
    payload: s::Operation,
) -> Result<s::ResultInfo> {
    let rev = sim.world.sources.revision();
    ensure!(rev == sim.world.trends.revision());
    let host = s::Admission {
        viewer: s::Access {
            active_world: scope,
            actor: id,
            public: &|_| true,
        },
        free_minutes: 60,
        approves: &|_| true,
    };
    let c = s::Command {
        world_id: scope.into(),
        actor: id,
        expected_revision: rev,
        expected_minute: sim.world.now.0,
        request_id: format!("source-{rev}"),
        target: target.clone(),
        payload,
    };
    let res = sim.confirm_source(&host, c.clone())?;
    ensure!(
        sim.confirm_source(&host, c)? == res && res.accepted && res.amount_minor == 0,
        "source action {res:?}"
    );
    Ok(res)
}

fn post(
    scope: &str,
    sim: &mut Sim,
    id: u32,
    p: v::Proposal,
    origin: t::Origin,
    read_event: Option<i64>,
) -> Result<t::Reference> {
    let a = account(id, read_event.is_some());
    let q = p.request;
    ensure!(
        q.actor_account_id == a.account_id
            && q.expected_revision == sim.world.trends.revision() as u64
    );
    let c = t::Command {
        request: t::Request {
            request_id: q.request_id,
            world_id: q.world_id,
            actor: id,
            read_event,
            expected_revision: q.expected_revision as i64,
            expected_minute: sim.world.now.0,
            origin,
            channel: t::Channel {
                app_id: a.app_id,
                account_id: a.account_id,
                service_key: a.service.key().into(),
            },
        },
        title: if read_event.is_some() {
            "Переложение"
        } else {
            "Партии хора"
        }
        .into(),
        text: q.payload.text.context("text")?,
    };
    let host = t::Admission {
        view: view(scope),
        actor: id,
        free_minutes: p.reserve_minutes as i64,
        read_minutes: 0,
        approves: &|_| true,
    };
    if let Some(seq) = read_event {
        // Same author, same seq, same post ID as in this world, but a different scope.
        let mut other_world = c.clone();
        let t::Origin::Remix { parent } = &mut other_world.request.origin else {
            anyhow::bail!("expected a remix")
        };
        parent.world_id = "joint130-other-world".into();
        ensure!(sim.publish_trend(&host, other_world)?.reason == t::Reason::Denied);
        let mut wrong = c.clone();
        wrong.request.read_event = Some(seq - 1);
        ensure!(!sim.publish_trend(&host, wrong)?.accepted);
        ensure!(
            !sim.publish_trend(
                &t::Admission {
                    read_minutes: 2,
                    view: view(scope),
                    ..host
                },
                c.clone()
            )?
            .accepted
        );
    }
    let r = sim.publish_trend(&host, c.clone())?;
    ensure!(
        r.accepted
            && sim.publish_trend(&host, c)? == r
            && r.cost_minutes == p.reserve_minutes as i64,
        "trend {r:?}"
    );
    Ok(r.target.unwrap())
}
fn run(path: &Path, seed: u64, scope: &str) -> Result<bool> {
    let mut sim = Sim::create(path, pack()?, seed, 60, brain())?;
    let start = sim.world.now.plus_minutes(360);
    sim.run_until(start)?;
    let (lead, product) = (1..=60)
        .find_map(|id| {
            v::decide(
                turn(scope, &sim, id, false),
                v::Occasion::Publish {
                    next_post_id: sim.world.next_post_id(),
                    idea: v::Idea {
                        topic: v::Topic::Choir,
                        from: v::From::Hobby,
                        seen_minute: start.0,
                        public_ok: true,
                    },
                },
                v::Strategy::Personal,
            )
            .map(|p| (id, p))
        })
        .context("no original")?;
    let root = post(scope, &mut sim, lead, product, t::Origin::Independent, None)?;
    let claim = sim.own_publication(scope, lead, root.post_id).unwrap();
    source(
        scope,
        &mut sim,
        lead,
        &claim,
        s::Operation::Attribute {
            origin: s::Origin::Primary {
                subject: lead,
                supports: true,
            },
        },
    )?;
    let mut offered = BTreeSet::new();
    let mut reads = 0;
    for tick in 1..=168 {
        let now = start.plus_minutes(tick * 60);
        if now < sim.world.now {
            continue;
        }
        sim.run_until(now)?;
        for id in 1..=60 {
            if id == lead || offered.contains(&id) {
                continue;
            }
            let Some(week) = sim.world.paths.get(&id).and_then(|x| x.last_week) else {
                continue;
            };
            if week < start || week > sim.world.now {
                continue;
            }
            offered.insert(id);
            let grant = |p: &aiworld_core::world::PostRec, _| {
                (p.id == root.post_id).then_some(a::Grant {
                    app_id: root.channel.app_id,
                    account_id: root.channel.account_id,
                    owner_id: lead,
                    post_id: root.post_id,
                    created_minute: start,
                    expires_minute: None,
                    cost_minutes: 2,
                    followers_known: None,
                    following: false,
                    can_follow: false,
                })
            };
            let Some(choice) = a::choose(
                &sim.world,
                a::Slot {
                    reader: id,
                    week,
                    start: sim.world.now,
                    policy: a::Policy::Personal,
                },
                &mut a::Memory::default(),
                grant,
            ) else {
                continue;
            };
            let Some(read) = choice.read else { continue };
            ensure!(
                read.post_id == root.post_id
                    && read.app_id == 1
                    && read.account_id == root.channel.account_id
            );
            let bill = source(scope, &mut sim, id, &claim, s::Operation::Read)?;
            ensure!(bill.cost_minutes == read.cost_minutes && bill.cost_minutes <= choice.budget);
            reads += 1;
            sim.run_until(sim.world.now.plus_minutes(bill.cost_minutes))?;
            let body = sim
                .world
                .posts
                .iter()
                .find(|p| p.id == root.post_id)
                .context("rotated out")?;
            let seen = v::Read {
                post_id: read.post_id,
                app_id: read.app_id,
                account_id: read.account_id,
                created_minute: body.at.0,
                expires_minute: None,
                public: true,
                text: &body.text,
                reader: account(id, false),
            };
            let Some(adapt) = v::decide(
                turn(scope, &sim, id, true),
                v::Occasion::Elsewhere(seen),
                v::Strategy::Personal,
            ) else {
                continue;
            };
            ensure!(
                adapt.meaning.act == v::Move::Reframe
                    && adapt.request.target_id == root.post_id as u64
                    && adapt.request.payload.source_account_id == Some(seen.reader.account_id)
            );
            let target = post(
                scope,
                &mut sim,
                id,
                adapt,
                t::Origin::Remix {
                    parent: root.clone(),
                },
                Some(bill.revision),
            )?;
            let quoted = sim.own_publication(scope, id, target.post_id).unwrap();
            let attest = source(
                scope,
                &mut sim,
                id,
                &quoted,
                s::Operation::Attribute {
                    origin: s::Origin::Retelling {
                        parent: claim.clone(),
                    },
                },
            )?;
            drop(sim);
            let sim = Sim::open_saved(path, pack()?, brain())?;
            let verified = sim
                .source_path(
                    &s::Access {
                        active_world: scope,
                        actor: id,
                        public: &|_| true,
                    },
                    &quoted,
                )
                .unwrap();
            let receipt = sim.trend_view(&view(scope), &target).unwrap();
            ensure!(
                receipt.crossings == 1
                    && receipt.path.len() == 2
                    && verified.len() == 2
                    && receipt.path[1].read_minutes == 0
            );
            for (node, credit) in verified.iter().zip(&receipt.path) {
                ensure!(
                    node.target.id == credit.target.post_id
                        && node.target.source_seq == credit.target.source_seq
                        && node.target.author == credit.target.author
                        && node.root == root.post_id
                );
            }
            println!(
                "{}",
                json!({"seed":seed,"offered_slots":offered.len(),"reads":reads,"source_read":bill.revision,"read_minutes":bill.cost_minutes,
                "attestation":attest.revision,"reloaded":receipt})
            );
            return Ok(true);
        }
    }
    println!(
        "{}",
        json!({"seed":seed,"offered_slots":offered.len(),"reads":reads,"reloaded":null})
    );
    Ok(false)
}
fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let folder = PathBuf::from(args.next().context("NEW_DIR")?);
    std::fs::create_dir(&folder)?;
    let mut completed = 0;
    for (case, seed) in args.enumerate() {
        let n = seed.parse()?;
        completed += usize::from(run(
            &folder.join(format!("{n}.db")),
            n,
            &format!("joint130-case-{case}"),
        )?);
    }
    ensure!(completed > 0, "no confirmed cross-service path");
    Ok(())
}
