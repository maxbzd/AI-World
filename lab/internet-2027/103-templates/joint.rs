// Compile only in the temporary #102 + #103 tree.
#[path = "worlds.rs"]
mod worlds;
use aiworld_core::{
    builder::*,
    events::Event,
    sim::Sim,
    templates::{Goal, Mode, propose},
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{
    env,
    path::{Path, PathBuf},
    time::Instant,
};

fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, worlds::pack()?, worlds::mind())
}
fn access(world: &str, actor: u32) -> Access<'_> {
    Access::Enabled {
        world_id: world,
        actor: Some(actor),
    }
}
fn request(s: &Sim, world: &str, actor: u32, target: Option<u64>, action: Action) -> Request {
    Request {
        world_id: world.into(),
        request_id: format!("tpl:{}:{}", actor, s.world.journal_revision),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target,
        action,
    }
}
fn perform(s: &mut Sim, r: Request) -> Result<Outcome> {
    let before = s.world.journal_revision;
    let scope = access(&r.world_id, r.actor);
    let out = s.builder_command(scope, r.clone())?;
    ensure!(
        out.accepted
            && out.reason == Reason::Applied
            && out.event_refs == [before + 1]
            && out.cost_minutes == 0
            && out.amount_minor == 0
    );
    let again = s.builder_command(scope, r.clone())?;
    ensure!(
        again.reason == Reason::Replayed
            && again.event_refs == out.event_refs
            && s.world.journal_revision == before + 1
    );
    Ok(out)
}
fn content(s: &Sim, actor: u32, goals: &[Goal]) -> Result<(Action, Content)> {
    let plan = propose(&s.world, actor, Mode::WithCards, goals)
        .map_err(|why| anyhow::anyhow!("resident {actor} declined: {why:?}"))?;
    let c: Content = serde_json::from_value(json!(&plan.payload.content))?;
    ensure!(c.valid(actor));
    let action = serde_json::from_value(json!({"kind":"create","payload":plan.payload}))?;
    Ok((action, c))
}
fn read(s: &Sim, world: &str, reader: u32, id: u64, v: u64) -> Result<Option<Published>> {
    s.read_builder(access(world, reader), |dir| {
        dir.open(&PageRef {
            world_id: world.into(),
            site_id: id,
            page_id: id,
            version: Some(v),
        })
    })
}
fn run(dir: &Path, seed: u64) -> Result<Value> {
    let file = dir.join(format!("{seed}.joint.db"));
    let world = &format!("tpl-{seed}");
    let base = open(&dir.join(format!("{seed}.base.db")))?;
    let before = base.world.digest();
    let mut s = worlds::create(&file, seed)?;
    let ids = worlds::sample(&s.world)?;
    let starting = serde_json::to_vec(&s.world.residents)?;
    let mut pages = vec![];
    let mut trace = Value::Null;
    let mut first = None;
    for (index, &actor) in ids.iter().enumerate() {
        let reader = ids[(index + 1) % ids.len()];
        let (action, c) = content(&s, actor, &[])?;
        let r = request(&s, world, actor, None, action);
        if index == 0 {
            let rejected = s.builder_command(access(world, reader), r.clone())?;
            ensure!(!rejected.accepted && rejected.reason == Reason::Unavailable);
            let disabled = s.builder_command(Access::Disabled, r.clone())?;
            ensure!(!disabled.accepted && disabled.reason == Reason::Disabled);
            let mut bad = r.clone();
            if let Action::Create {
                ref mut content, ..
            } = bad.action
            {
                content.blocks.push(Block::Contacts {
                    resident_id: reader,
                });
            }
            let invalid = s.builder_command(access(world, actor), bad)?;
            ensure!(!invalid.accepted && invalid.reason == Reason::Invalid);
            ensure!(s.world.journal_revision == r.expected_revision);
            first = Some(r.clone());
        }
        let created = perform(&mut s, r.clone())?;
        let page = created.page_id.unwrap();
        ensure!(read(&s, world, reader, page, 1)?.is_none());
        ensure!(
            s.read_builder(access(world, reader), |d| d.workspace(page))?
                .is_none()
        );
        if index == 0 {
            drop(s);
            s = open(&file)?;
            let replay = s.builder_command(access(world, actor), r.clone())?;
            ensure!(replay.reason == Reason::Replayed && replay.page_id == Some(page));
            let mut stale = r.clone();
            stale.request_id.push_str(":new");
            ensure!(s.builder_command(access(world, actor), stale)?.reason == Reason::Stale);
            ensure!(
                s.read_builder(access(world, actor), |d| d.workspace(page))?
                    .unwrap()
                    .content
                    == c
            );
        }
        let issue = request(&s, world, actor, Some(page), Action::Publish);
        let issued = perform(&mut s, issue)?;
        let p = read(&s, world, reader, page, 1)?.unwrap();
        ensure!(
            p.content == c
                && p.source_seq == created.revision
                && p.published_seq == issued.revision
                && p.page.owner_id == actor
        );
        if p.page.route == "/diary" {
            ensure!(
                s.read_builder(access(world, reader), |d| d.diary(actor))?
                    .iter()
                    .any(|item| item.key.page_id == page)
            );
        }
        if index == 0 {
            trace = json!({"world_id":world,"author":actor,"reader":reader,"before":r.expected_revision,"page":p,"replay_after_restart":true});
        }
        pages.push((reader, page, c));
    }
    let actor = ids[0];
    let (reader, page, _) = pages[0];
    let (_, edited) = content(
        &s,
        actor,
        &[Goal::Club, Goal::Diary, Goal::Portfolio, Goal::Guide],
    )?;
    let save = request(
        &s,
        world,
        actor,
        Some(page),
        Action::Save {
            content: edited.clone(),
        },
    );
    let draft = perform(&mut s, save)?;
    ensure!(
        read(&s, world, reader, page, 2)?.is_none()
            && read(&s, world, reader, page, 1)?.unwrap().content == pages[0].2
    );
    let publish = request(&s, world, actor, Some(page), Action::Publish);
    let new = perform(&mut s, publish)?;
    ensure!(
        s.read_builder(access("other-world", actor), |d| d.workspace(page))
            .is_err()
    );
    ensure!(
        s.builder_command(access("other-world", actor), first.unwrap())?
            .reason
            == Reason::Unavailable
    );
    ensure!(starting == serde_json::to_vec(&s.world.residents)? && s.world.now == s.world.start);
    let start = Instant::now();
    s.run_until(SimTime(s.world.now.0 + 7 * 1440))?;
    let step = start.elapsed().as_micros();
    let fingerprint = s.world.digest();
    drop(s);
    let s = open(&file)?;
    ensure!(s.world.digest() == fingerprint);
    for (reader, id, c) in &pages {
        ensure!(read(&s, world, *reader, *id, 1)?.unwrap().content == *c);
    }
    ensure!(read(&s, world, reader, page, 2)?.unwrap().content == edited);
    let other: Vec<_> = s
        .store
        .load_events()?
        .into_iter()
        .filter(|(_, e)| !matches!(e, Event::Builder { .. }))
        .collect();
    ensure!(serde_json::to_vec(&other)? == serde_json::to_vec(&base.store.load_events()?)?);
    ensure!(serde_json::to_vec(&s.world.residents)? == serde_json::to_vec(&base.world.residents)?);
    ensure!(before == open(&dir.join(format!("{seed}.base.db")))?.world.digest());
    Ok(
        json!({"seed":seed,"pages":pages.len(),"after_reload":pages.len()+1,"builder_events":s.world.journal_revision-other.len() as i64,
        "unchanged_events":other.len(),"step_us":step,"trace":trace,"edit_seq":draft.revision,"v2_seq":new.revision}),
    )
}
fn main() -> Result<()> {
    let dir = PathBuf::from(env::args().nth(1).expect("baseline directory"));
    for arg in env::args().skip(2) {
        println!("{}", run(&dir, arg.parse()?)?);
    }
    Ok(())
}
