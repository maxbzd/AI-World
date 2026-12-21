//! Copy into core/src/bin/ only in the disposable four-pin checkout.
use aiworld_core::{
    addresses::{Access, Action, Request as AddressRequest, Resolution},
    communities::Command,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    policy::{
        Policy, Target, Viewer,
        r6::{Archive, HISTORY},
    },
    sim::Sim,
    social::hidden::{self, Move, Record},
};
use anyhow::{Result, ensure};
use std::path::Path;
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn go(s: &mut Sim, actor: u32, action: Move) -> Result<()> {
    let step = s.world.hidden.step(actor) + 1;
    ensure!(hidden::submit(
        s,
        Record {
            actor,
            step,
            action
        }
    )?);
    Ok(())
}
fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let dir = args.next().expect("fresh DB path");
    let packdir = args.next().expect("pack");
    let seed = args.next().expect("seed").parse()?;
    let pack = || Pack::load(Path::new(&packdir));
    let mut s = Sim::create(Path::new(&dir), pack()?, seed, 48, brain())?;
    let ids = s
        .world
        .residents
        .values()
        .filter(|r| r.age(s.world.now) >= 20 && r.age(s.world.now) < 55 && r.cash_minor >= 2000)
        .map(|r| r.id)
        .take(3)
        .collect::<Vec<_>>();
    ensure!(ids.len() == 3);
    let (host, hero) = (ids[0], ids[1]);
    let public = "Афиша для чтения";
    let secret = "Реплика внутри круга";
    let post = s.act_now(
        host,
        "Публикация",
        vec![Primitive::Post {
            text: public.into(),
            topic: "город".into(),
        }],
        s.world.now,
    )?;
    ensure!(post.len() == 1 && post[0].ok);
    let original = s.world.posts.last().unwrap().id;
    s.enable_communities(true)?;
    let b = s.community_board(Some(host))?.unwrap();
    let scope = b.world_id.clone();
    let r = s.community_change(
        host,
        b.intent(
            host,
            "joint164-found".into(),
            None,
            Command::Found {
                channel: "Городская мастерская".into(),
                local: true,
            },
        ),
    )?;
    ensure!(r.accepted, "upstream community refused: {:?}", r);
    go(&mut s, hero, Move::Story)?;
    go(&mut s, hero, Move::Accept { room: 3 })?;
    go(
        &mut s,
        hero,
        Move::Discuss {
            room: 3,
            text: secret.into(),
        },
    )?;
    let rev = s.world.journal_revision;
    let owner = Access::Enabled {
        world_id: &scope,
        actor: Some(host),
    };
    let reader = Access::Enabled {
        world_id: &scope,
        actor: None,
    };
    let name = "atelier-164.sim";
    let outcome = s.address_command(
        owner,
        AddressRequest {
            world_id: scope.clone(),
            request_id: "joint164-reg".into(),
            expected_minute: s.world.now.0,
            expected_revision: rev,
            actor: host,
            target: name.into(),
            action: Action::Register {
                days: 1,
                amount_minor: 100,
            },
        },
    )?;
    ensure!(outcome.accepted, "upstream lease refused: {:?}", outcome);
    ensure!(matches!(
        s.read_addresses(reader, |d| d.lookup(name, None))?,
        Resolution::NoPage
    ));
    let check = |s: &Sim| -> Result<()> {
        let source = Archive {
            sim: s,
            world_id: &scope,
            revision: s.world.journal_revision as u64,
        };
        let p = Policy::new(Some(&source), Viewer::Observer);
        let target = Target::post(&scope, HISTORY, original);
        ensure!(p.open(&target).is_some_and(|o| o.text == public));
        ensure!(p.search(&[target], secret).is_empty());
        ensure!(!serde_json::to_string(&s.community_board(None)?)?.contains(secret));
        ensure!(hidden::view(&s.world, None, Some(3), "")["open"].is_null());
        ensure!(
            hidden::view(&s.world, Some(hero), Some(3), "")["open"]["lines"][0]["text"] == secret
        );
        ensure!(matches!(
            s.read_addresses(reader, |d| d.lookup(name, None))?,
            Resolution::NoPage
        ));
        Ok(())
    };
    check(&s)?;
    let rev = s.world.journal_revision;
    drop(s);
    let s = Sim::open_saved(Path::new(&dir), pack()?, brain())?;
    ensure!(rev == s.world.journal_revision);
    check(&s)?;
    println!(
        "seed={seed} revision={rev} public_post={original} 96-open/search,100-lease/lookup,118-board,164-member/observer,strict-replay=ok"
    );
    Ok(())
}
