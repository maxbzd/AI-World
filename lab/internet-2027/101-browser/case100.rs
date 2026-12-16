//! Build and then transfer one controlled address in a disposable application save.
//! Never linked to the viewer or production binary.
use aiworld_core::{
    addresses::{Access, Action, Kind, ObjectRef, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;

fn command(sim: &mut Sim, scope: &str, actor: u32, action: Action) -> Result<i64> {
    let revision = sim.world.journal_revision;
    let result = sim.address_command(
        Access::Enabled {
            world_id: scope,
            actor: Some(actor),
        },
        Request {
            actor,
            world_id: scope.into(),
            request_id: format!("case101:{actor}:{revision}"),
            expected_minute: sim.world.now.0,
            expected_revision: revision,
            target: "circle.sim".into(),
            action,
        },
    )?;
    ensure!(
        result.accepted && result.event_ids == [revision + 1],
        "{result:?}"
    );
    Ok(result.revision)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let dir = Path::new(&args[1]);
    ensure!(dir.join("case101.test-only").is_file());
    let scope = &args[2];
    ensure!(
        scope.starts_with('w')
            && scope
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-')
    );
    let world = dir.join("worlds").join(scope);
    let mut sim = Sim::open_saved(
        &world.join("world.db"),
        Pack::load(&world.join("pack"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let people: Vec<_> = sim
        .world
        .residents
        .values()
        .filter(|r| (20..=55).contains(&r.age(sim.world.now)) && r.cash_minor >= 1000)
        .map(|r| r.id)
        .take(3)
        .collect();
    ensure!(people.len() == 3);
    let (owner, buyer, reader) = (people[0], people[1], people[2]);
    let bind = |id| Action::Bind {
        page: ObjectRef {
            id,
            kind: Kind::Post,
            version: 1,
            world_id: scope.clone(),
            site_id: None,
        },
    };
    let before = sim.world.residents[&owner].cash_minor;
    let to = match args[3].as_str() {
        "start" => {
            ensure!(sim.world.posts.is_empty());
            for (id, text) in [
                (owner, "Занятия по рисунку"),
                (buyer, "Книжный обмен"),
                (reader, "Смотрите circle.sim"),
            ] {
                let result = sim.act_now(
                    id,
                    "Объявление",
                    vec![Primitive::Post {
                        text: text.into(),
                        topic: "Кружок".into(),
                    }],
                    sim.world.now,
                )?;
                ensure!(result.len() == 1 && result[0].ok);
            }
            ensure!(sim.world.posts.len() == 3);
            let registration = command(
                &mut sim,
                scope,
                owner,
                Action::Register {
                    days: 1,
                    amount_minor: 100,
                },
            )?;
            let post = sim.world.posts[0].id;
            let seq = command(&mut sim, scope, owner, bind(post.into()))?;
            ensure!(seq == registration + 1);
            post
        }
        "transfer" => {
            ensure!(sim.world.posts.len() == 3);
            let post = sim.world.posts[1].id;
            let offer_seq = command(&mut sim, scope, owner, Action::Offer { recipient: buyer })?;
            command(&mut sim, scope, buyer, Action::Accept { offer_seq })?;
            command(&mut sim, scope, buyer, bind(post.into()))?;
            ensure!(sim.world.residents[&owner].cash_minor == before);
            post
        }
        _ => anyhow::bail!("unknown case"),
    };
    println!(
        "{}",
        serde_json::json!({
            "from": sim.world.posts[2].id, "to":to, "seq":sim.world.journal_revision,
            "owner":owner, "buyer":buyer, "reader":reader,
            "owner_before":before,"owner_after":sim.world.residents[&owner].cash_minor
        })
    );
    Ok(())
}
