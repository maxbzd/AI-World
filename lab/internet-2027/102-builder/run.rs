//! Controlled interventions, not claims about autonomous adoption.
use aiworld_core::{
    builder::*,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{path::Path, time::Instant};

#[cfg(test)]
#[path = "tests.rs"]
mod tests;

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, brain())
}
fn access(scope: &str, actor: Option<u32>) -> Access<'_> {
    Access::Enabled {
        world_id: scope,
        actor,
    }
}
fn request(s: &Sim, scope: &str, actor: u32, target: Option<u64>, action: Action) -> Request {
    Request {
        request_id: format!("{}:{}", actor, s.world.journal_revision),
        world_id: scope.into(),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target,
        action,
    }
}
fn perform(
    s: &mut Sim,
    scope: &str,
    actor: u32,
    target: Option<u64>,
    action: Action,
) -> Result<u64> {
    let r = request(s, scope, actor, target, action);
    let before = s.world.journal_revision;
    let receipt = s.builder_command(access(scope, Some(actor)), r.clone())?;
    ensure!(
        receipt.reason == Reason::Applied
            && receipt.accepted
            && receipt.cost_minutes == 0
            && receipt.amount_minor == 0
            && receipt.event_refs == vec![before + 1],
        "{receipt:?}"
    );
    let repeat = s.builder_command(access(scope, Some(actor)), r)?;
    ensure!(
        repeat.reason == Reason::Replayed
            && repeat.event_refs == receipt.event_refs
            && repeat.revision == before + 1
            && s.world.journal_revision == before + 1
    );
    Ok(receipt.page_id.unwrap())
}
fn initial(owner: u32) -> Vec<Content> {
    let image = |city: &str| Image {
        city: city.into(),
        alt: format!("Панорама · {city}"),
    };
    vec![
        Content {
            title: "Курс городской зарисовки".into(),
            blocks: vec![
                Block::Text {
                    text: "Учимся строить перспективу на набережной".into(),
                },
                Block::Document {
                    title: "План занятия".into(),
                    text: "Линия горизонта и точки схода".into(),
                },
                Block::Contacts { resident_id: owner },
            ],
        },
        Content {
            title: "Каталог керамиста".into(),
            blocks: vec![
                Block::Gallery {
                    images: vec![image("kyiv"), image("warsaw")],
                },
                Block::Portfolio {
                    title: "Города на глине".into(),
                    description: "Панорамы для серии чашек".into(),
                },
                Block::Product {
                    title: "Чашка «Река»".into(),
                    amount_minor: 12345,
                },
            ],
        },
        Content {
            title: "Афиша · Музыка в городе".into(),
            blocks: vec![
                Block::Photo {
                    image: image("berlin"),
                },
                Block::Schedule {
                    title: "Сет на крыше".into(),
                    start_minute: 2600,
                    duration_minutes: 75,
                },
            ],
        },
    ]
}
fn create(content: Content) -> Action {
    Action::Create {
        route: "/start".into(),
        site_id: None,
        content,
    }
}
fn ids(s: &Sim) -> Vec<u32> {
    s.world
        .residents
        .values()
        .filter(|r| {
            r.alive
                && r.age(s.world.now) >= 18
                && !s.world.businesses.values().any(|b| b.owner == r.id)
        })
        .map(|r| r.id)
        .collect()
}
fn without_contacts(content: &Content) -> Content {
    let mut content = content.clone();
    content
        .blocks
        .retain(|b| !matches!(b, Block::Contacts { .. }));
    content
}
fn open_page(s: &Sim, key: &PageRef) -> Result<Published> {
    s.read_builder(access(&key.world_id, None), |dir| dir.open(key))?
        .ok_or_else(|| anyhow::anyhow!("missing page"))
}
fn key(scope: &str, id: u64, version: u64) -> PageRef {
    PageRef {
        world_id: scope.into(),
        site_id: id,
        page_id: id,
        version: Some(version),
    }
}
fn exercise(s: &mut Sim, scope: &str) -> Result<Value> {
    let people = ids(s);
    ensure!(people.len() >= 4);
    let actor = people[0];
    let editor = people[1];
    let controls = initial(actor);
    let mut pages = vec![];
    for (&owner, c) in people.iter().zip(&controls) {
        let id = perform(s, scope, owner, None, create(c.clone()))?;
        let reference = key(scope, id, 1);
        ensure!(
            s.read_builder(access(scope, None), |d| d.open(&reference))?
                .is_none()
        );
        perform(s, scope, owner, Some(id), Action::Publish)?;
        let issue = open_page(s, &reference)?;
        ensure!(issue.content == without_contacts(c));
        ensure!(issue.page.owner_id.is_none() && issue.author.is_none());
        pages.push(id);
    }
    let id = pages[0];
    perform(
        s,
        scope,
        actor,
        Some(id),
        Action::Collaborate {
            editor,
            allow: true,
        },
    )?;
    let v1 = open_page(s, &key(scope, id, 1))?;
    let mut next = controls[0].clone();
    next.title.push_str(" · обновлён");
    // A fourth composition with no new executable block or special profession.
    next.blocks.insert(0, controls[2].blocks[0].clone());
    next.blocks.push(controls[1].blocks[2].clone());
    let losing = request(
        s,
        scope,
        actor,
        Some(id),
        Action::Save {
            content: v1.content.clone(),
        },
    );
    perform(
        s,
        scope,
        editor,
        Some(id),
        Action::Save {
            content: next.clone(),
        },
    )?;
    ensure!(
        s.builder_command(access(scope, Some(actor)), losing.clone())?
            .reason
            == Reason::Stale
    );
    ensure!(open_page(s, &key(scope, id, 1))? == v1);
    ensure!(
        s.read_builder(access(scope, Some(actor)), |d| d.workspace(id))?
            .unwrap()
            .content
            == next
    );
    perform(s, scope, actor, Some(id), Action::Publish)?;
    let v2 = open_page(s, &key(scope, id, 2))?;
    ensure!(v2.content == without_contacts(&next) && v2.author.is_none());
    perform(s, scope, actor, Some(id), Action::Rollback { version: 1 })?;
    let v3 = open_page(s, &key(scope, id, 3))?;
    ensure!(v3.content == v1.content && v3.published_seq > v2.published_seq);
    let all = [v1, v2, v3];
    let mut errors = [0; 3];
    for end in 1..all.len() {
        for old in &all[..end] {
            // Same historical reads, A: latest by ID; B: immutable array;
            // C: actual ACL-checked resolver with the same pinned key.
            let a = &all[end];
            let b = &all[old.page.key.version.unwrap() as usize - 1];
            let c = open_page(s, &old.page.key)?;
            for (i, resolved) in [a, b, &c].into_iter().enumerate() {
                errors[i] += u32::from(resolved != old);
            }
        }
    }
    let Action::Save { content: lost } = losing.action else {
        unreachable!()
    };
    let overwrite = u32::from(lost != next);
    Ok(
        json!({"actors":&people[..3],"page_ids":pages,"owner":actor,"editor":editor,
         "references":all.iter().map(|e|(&e.page.key,e.source_seq,e.published_seq)).collect::<Vec<_>>(),
         "wrong_release_abc":errors,"overwrites_abc":[overwrite,overwrite,0]}),
    )
}
fn journal(s: &Sim) -> Result<(Vec<String>, Vec<String>, Vec<u64>)> {
    let mut records = vec![];
    let mut builder = vec![];
    let mut times = vec![0; 4];
    for (t, event) in s.store.load_events()? {
        let raw = serde_json::to_string(&(t, &event))?;
        if let Event::Builder { .. } = &event {
            builder.push(raw)
        } else {
            records.push(raw)
        }
        if let Event::ActionResolved { actions, .. } = event {
            for a in actions.into_iter().filter(|a| a.ok) {
                times[0] += a.minutes as u64;
                match a.primitive {
                    Primitive::Meet { .. } => times[1] += 1,
                    Primitive::Message { .. } => times[2] += 1,
                    Primitive::SpendTime { .. } => times[3] += a.minutes as u64,
                    _ => {}
                }
            }
        }
    }
    Ok((records, builder, times))
}
pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let output = args.next().expect("new directory");
    let seed: u64 = args.next().expect("seed").parse()?;
    let root = Path::new(&output);
    std::fs::create_dir(root)?;
    let scope = format!("builder-{seed}");
    let base = root.join("base.db");
    let old = Sim::create(&base, pack()?, seed, 16, brain())?;
    let mut normal = None;
    let mut edited = None;
    let order = if seed % 2 == 0 {
        ["a", "b", "bb", "aa"]
    } else {
        ["b", "a", "aa", "bb"]
    };
    for kind in order {
        let path = root.join(format!("{kind}.db"));
        old.fork(&path, None)?;
        let mut s = open(&path)?;
        ensure!(old.world.digest() == s.world.digest());
        let start = Instant::now();
        let trace = if kind.starts_with('b') {
            exercise(&mut s, &scope)?
        } else {
            Value::Null
        };
        let write_us = start.elapsed().as_micros();
        let before = s.world.digest();
        drop(s);
        let mut s = open(&path)?;
        ensure!(s.world.digest() == before);
        let start = Instant::now();
        s.run_until(s.world.now.plus_days(1))?;
        let day_us = start.elapsed().as_micros();
        let digest = s.world.digest();
        drop(s);
        let s = open(&path)?;
        ensure!(s.world.digest() == digest);
        let (events, edits, time) = journal(&s)?;
        ensure!(!events.is_empty());
        if !trace.is_null() {
            for version in 1..=3 {
                let ref1 = key(&scope, trace["page_ids"][0].as_u64().unwrap(), version);
                ensure!(open_page(&s, &ref1)?.page.key == ref1)
            }
            ensure!(edits.len() == 10);
        }
        ensure!(normal.get_or_insert_with(|| events.clone()) == &events);
        if kind.starts_with('b') {
            ensure!(edited.get_or_insert_with(|| edits.clone()) == &edits)
        }
        let wallet: i64 = s.world.residents.values().map(|r| r.cash_minor).sum();
        let total = edits.iter().map(|x| x.len()).sum::<usize>();
        drop(s);
        println!(
            "{}",
            json!({"seed":seed,"control":kind,"digest":format!("{digest:016x}"),"events":events.len(),"edits":edits.len(),"trace":trace,"edit_bytes":total,"db_bytes":std::fs::metadata(path)?.len(),"write_us":write_us,"day_us":day_us,
          "wallet_minor":wallet,"action_minutes":time[0],"meet_ok":time[1],"message_ok":time[2],"spend_minutes":time[3]})
        );
    }
    Ok(())
}
