//! Standalone hand-off to #107. Place only in the isolated #92 + #100 assembly.
use aiworld_core::{
    addresses as addr,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    registry as reg,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;

const WORLD: &str = "handoff-100";
const ROUTE: &str = "circle.sim/day";

fn access(actor: u32) -> addr::Access<'static> {
    addr::Access::Enabled {
        world_id: WORLD,
        actor: Some(actor),
    }
}

fn publish(sim: &mut Sim, author: u32, text: &str) -> Result<u64> {
    let id = sim.world.next_post_id();
    let posts = sim.act_now(
        author,
        "Кружок",
        vec![Primitive::Post {
            text: text.into(),
            topic: "керамика".into(),
        }],
        sim.world.now,
    )?;
    ensure!(
        posts.len() == 1
            && posts[0].ok
            && sim
                .world
                .posts
                .last()
                .is_some_and(|p| p.author == author && p.id == id && p.text == text)
    );
    Ok(id.into())
}

fn command(sim: &mut Sim, actor: u32, target: &str, action: addr::Action) -> Result<()> {
    let rev = sim.world.journal_revision;
    let request = addr::Request {
        world_id: WORLD.into(),
        request_id: format!("route:{rev}"),
        actor,
        expected_revision: rev,
        expected_minute: sim.world.now.0,
        target: target.into(),
        action,
    };
    let answer = sim.address_command(access(actor), request)?;
    ensure!(
        answer.accepted && answer.event_ids == [rev + 1] && answer.reason == addr::Reason::Applied
    );
    Ok(())
}

fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let file = args.next().expect("new world file");
    let file = Path::new(&file);
    let seed = args.next().expect("seed").parse()?;
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(file, pack()?, seed, 16, brain())?;
    let actors: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| {
            r.age(s.world.now) >= 18
                && r.cash_minor >= 100
                && !s.world.businesses.values().any(|b| b.owner == r.id)
        })
        .take(2)
        .map(|r| r.id)
        .collect();
    ensure!(actors.len() == 2);
    let (a, b) = (actors[0], actors[1]);
    let n = s.world.businesses.len();
    let site = s.registry_command(
        reg::Access::Enabled {
            world_id: WORLD,
            actor: Some(a),
        },
        reg::Request {
            request_id: "site".into(),
            world_id: WORLD.into(),
            actor: a,
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            target: None,
            action: reg::Action::CreateSite {
                name: "Керамический кружок".into(),
                app: None,
                business_id: None,
                visibility: reg::Visibility::Public,
            },
        },
    )?;
    ensure!(site.accepted && site.reason == reg::Reason::Applied && s.world.businesses.len() == n);
    let site = site.result.unwrap();
    let bind = |id| addr::Action::Bind {
        page: addr::ObjectRef {
            world_id: WORLD.into(),
            kind: addr::Kind::Page,
            id,
            site_id: Some(site.id),
            version: site.version.unwrap(),
        },
    };
    let first = publish(&mut s, a, "Встреча в субботу")?;
    command(
        &mut s,
        a,
        "circle.sim",
        addr::Action::Register {
            days: 1,
            amount_minor: 100,
        },
    )?;
    command(&mut s, a, ROUTE, bind(first))?;
    let post = publish(&mut s, a, &format!("Расписание: {ROUTE}"))?;
    let source = addr::ObjectRef {
        world_id: WORLD.into(),
        kind: addr::Kind::Post,
        id: post,
        version: 1,
        site_id: None,
    };
    let rev = s.world.journal_revision;
    let digest = s.world.digest();
    let addr::Resolution::Open { link } =
        s.read_addresses(access(b), |d| d.lookup(ROUTE, Some(source.clone())))?
    else {
        anyhow::bail!("reader has no link")
    };
    ensure!(link.destination.id == first && link.source == Some(source.clone()));
    ensure!(s.world.journal_revision == rev && s.world.digest() == digest);
    drop(s);
    let mut s = Sim::open_saved(file, pack()?, brain())?;
    ensure!(
        s.read_addresses(access(b), |d| d.follow(&link))?
            == (addr::Resolution::Open { link: link.clone() })
    );
    ensure!(s.world.journal_revision == rev && s.world.digest() == digest);
    let revised = publish(&mut s, a, "Встреча перенесена на воскресенье")?;
    command(&mut s, a, ROUTE, bind(revised))?;
    drop(s);
    let s = Sim::open_saved(file, pack()?, brain())?;
    let old = s.read_addresses(access(b), |d| d.follow(&link))?;
    let current = s.read_addresses(access(b), |d| d.lookup(ROUTE, None))?;
    ensure!(
        old == addr::Resolution::Archived
            && matches!(current,addr::Resolution::Open{ref link} if link.destination.id==revised)
    );
    ensure!(
        s.world
            .posts
            .iter()
            .any(|p| u64::from(p.id) == first && p.author == a)
    );
    ensure!(s.world.journal_revision == rev + 2 && s.world.businesses.len() == n);
    println!(
        "{}",
        serde_json::json!({"seed":seed,"world_id":WORLD,"owner":a,"reader":b,"site":site,"source_seq":rev,"initial":link,"after":old,"typed":current,"end_seq":s.world.journal_revision})
    );
    Ok(())
}
