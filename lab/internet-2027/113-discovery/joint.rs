//! New synthetic saves and assigned publisher interventions, not real people.
mod bridge;
use aiworld_core::{
    builder as b,
    discovery::web as d,
    index as i,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use bridge::{Bridge, Pages};
use serde_json::json;
use std::path::Path;
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn cmd(s: &mut Sim, save: &str, actor: u32, target: Option<u64>, action: b::Action) -> Result<u64> {
    let before = s.world.journal_revision;
    let access = b::Access::Enabled {
        world_id: save,
        actor: Some(actor),
    };
    let r = b::Request {
        request_id: format!("n113:{}", before),
        world_id: save.into(),
        actor,
        expected_revision: before,
        expected_minute: s.world.now.0,
        target,
        action,
    };
    let first = s.builder_command(access, r.clone())?;
    ensure!(
        first.accepted
            && first.reason == b::Reason::Applied
            && first.event_refs == vec![before + 1]
            && first.cost_minutes == 0
            && first.amount_minor == 0,
        "{first:?}"
    );
    let repeat = s.builder_command(access, r)?;
    ensure!(
        repeat.reason == b::Reason::Replayed
            && repeat.event_refs == first.event_refs
            && s.world.journal_revision == before + 1
    );
    first.page_id.context("no receipt")
}
fn content(text: &str) -> b::Content {
    b::Content {
        title: "#город Кружок".into(),
        blocks: vec![b::Block::Text { text: text.into() }],
    }
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let db = Path::new(&args[1]);
    let seed: u64 = args[2].parse()?;
    let save = args[3].as_str();
    let mut sim = Sim::create(db, pack()?, seed, 48, brain())?;
    sim.run_until(sim.world.now.plus_days(21))?;
    let people: Vec<_> = sim
        .world
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(sim.world.now) >= 18)
        .map(|r| r.id)
        .collect();
    ensure!(people.len() >= 9);
    let viewer = d::Viewer::Resident(people[8]);
    let mut book = d::Discovery::enable(save, viewer).context("invalid host")?;
    let mut index = i::Index::enabled(save);
    let n_posts;
    let fixed;
    let citation;
    {
        let archive = i::r6::Archive::new(&sim, save, sim.world.journal_revision.try_into()?)
            .context("missing archive")?;
        index.sync(&archive)?;
        let src = Bridge {
            sim: &sim,
            index: &index,
            source: &archive,
        };
        let hits = book
            .browse(&src, None, d::Order::Popular, 32)
            .context("R6 offline")?;
        ensure!(!hits.is_empty() && hits.len() <= 32);
        n_posts = hits.len();
        // Natural, fixed day-21 inventory, four identical display slots;
        // no simulated click. This isolates allocation from later life changes.
        let compare = |order| -> Result<_> {
            let four = book.browse(&src, None, order, 4).context("fixed budget")?;
            let mut authors = std::collections::BTreeSet::new();
            let mut small = std::collections::BTreeSet::new();
            let mut likes = 0;
            let mut seq = vec![];
            for card in &four {
                let p = sim
                    .world
                    .posts
                    .iter()
                    .find(|p| u64::from(p.id) == card.target.id)
                    .context("post")?;
                authors.insert(p.author);
                if !sim
                    .world
                    .residents
                    .values()
                    .any(|r| r.following.contains(&p.author))
                {
                    small.insert(p.author);
                }
                likes += u64::from(p.likes);
                seq.push(card.source_seq);
            }
            Ok(
                json!({"slots":four.len(),"authors":authors.len(),"small":small.len(),"likes":likes,"source_seq":seq}),
            )
        };
        fixed = json!({"popular":compare(d::Order::Popular)?,"rotate":compare(d::Order::Rotate(seed))?});
        ensure!(fixed["popular"]["slots"] == fixed["rotate"]["slots"]);
        ensure!(book.open(&src, None, &hits[0].target).as_ref() == Some(&hits[0]));
    }
    // An assigned real #80 post, not a claim that MockMind authored a link.
    {
        use aiworld_core::model::{Delta, Primitive};
        let post = sim
            .world
            .posts
            .iter()
            .rev()
            .find(|p| p.at <= sim.world.now)
            .context("no post")?;
        let cited = post.id;
        let actor = *people
            .iter()
            .find(|&&id| {
                id != post.author
                    && id != people[8]
                    && sim.world.residents[&id].posts_today(sim.world.now) == 0
            })
            .context("no publisher")?;
        let action = sim.act_now(
            actor,
            "Ссылка на обсуждение",
            vec![Primitive::Post {
                text: format!("Местная история [[post:{cited}:1]]"),
                topic: "город".into(),
            }],
            sim.world.now,
        )?;
        ensure!(action.len() == 1 && action[0].ok);
        let source = action[0]
            .effects
            .iter()
            .find_map(|(id, delta)| match delta {
                Delta::Post { id: post, .. } if *id == actor => Some(*post),
                _ => None,
            })
            .context("no publication")?;
        let archive = i::r6::Archive::new(&sim, save, sim.world.journal_revision.try_into()?)
            .context("archive update")?;
        index.sync(&archive)?;
        let src = Bridge {
            sim: &sim,
            index: &index,
            source: &archive,
        };
        let cursor = |id: u32| d::Target {
            world_id: save.into(),
            kind: d::Kind::Post,
            id: id.into(),
            app_id: Some(i::r6::HISTORY),
            version: 1,
        };
        let original = book
            .open(&src, Some(&cursor(source)), &cursor(cited))
            .context("wrong citation")?;
        let incoming = book.incoming(&src, &cursor(cited)).context("incoming")?;
        let evidence = incoming
            .iter()
            .find(|c| c.target == cursor(source))
            .context("no referrer")?;
        ensure!(
            original.source_seq < evidence.source_seq
                && evidence.source_seq == sim.world.journal_revision as u64
        );
        citation = json!({"source":evidence,"target":original,"minutes":action[0].minutes});
    }
    // Allocate standalone website identities first. Drafts never rank.
    let mut ids = vec![];
    for &actor in &people[..8] {
        ids.push(cmd(
            &mut sim,
            save,
            actor,
            None,
            b::Action::Create {
                site_id: None,
                route: "/start".into(),
                content: content("Закрытый черновик"),
            },
        )?);
    }
    let target = |i: usize, v: u64| d::Target {
        world_id: save.into(),
        kind: d::Kind::Page,
        app_id: None,
        id: ids[i],
        version: v,
    };
    let mut index = i::Index::enabled(save);
    {
        let pages = Pages::read(&sim, save).context("draft read")?;
        index.sync(&pages)?;
        let src = Bridge {
            sim: &sim,
            index: &index,
            source: &pages,
        };
        ensure!(book.browse(&src, None, d::Order::Popular, 4) == Some(vec![]));
    }
    // 0←1,2. Within the separate 3→4→5→3 ring, all three votes
    // have zero weight. 6 and 7 are small independent publications.
    for (n, links) in [
        vec![],
        vec![0, 0],
        vec![0],
        vec![4],
        vec![5],
        vec![3],
        vec![],
        vec![],
    ]
    .iter()
    .enumerate()
    {
        let mut text = format!("Кружок {n}. Встреча в 10:00.");
        for k in links {
            text += &format!(" [[page:{}:1]]", ids[*k]);
        }
        cmd(
            &mut sim,
            save,
            people[n],
            Some(ids[n]),
            b::Action::Save {
                content: content(&text),
            },
        )?;
        cmd(&mut sim, save, people[n], Some(ids[n]), b::Action::Publish)?;
    }
    let (initial, pop, rotate);
    {
        let pages = Pages::read(&sim, save).context("bad pages")?;
        index.sync(&pages)?;
        let src = Bridge {
            sim: &sim,
            index: &index,
            source: &pages,
        };
        let hits = book
            .browse(&src, Some("город"), d::Order::Popular, 8)
            .context("no shelf")?;
        ensure!(hits.len() == 8 && hits[0].target == target(0, 1) && hits[0].incoming_groups == 2);
        ensure!(hits[1..].iter().all(|v| v.incoming_groups == 0));
        ensure!(book.incoming(&src, &target(0, 1)).unwrap().len() == 2);
        for n in 3..=5 {
            ensure!(book.incoming(&src, &target(n, 1)).unwrap().len() == 1);
        }
        initial = book
            .open(&src, Some(&target(1, 1)), &target(0, 1))
            .context("no link")?;
        ensure!(
            book.open(&src, Some(&target(6, 1)), &target(0, 1))
                .is_none()
        );
        ensure!(book.open(&src, None, &target(0, 2)).is_none());
        // Exactly four opportunities x one slot, with the identical inventory.
        let sample = |rot: bool| -> Vec<_> {
            (0..4)
                .map(|k| {
                    let rule = if rot {
                        d::Order::Rotate(seed.wrapping_add(k))
                    } else {
                        d::Order::Popular
                    };
                    book.browse(&src, None, rule, 1).unwrap()[0].target.id
                })
                .collect()
        };
        pop = sample(false);
        rotate = sample(true);
        ensure!(
            book.subscribe(&src, &initial.target) == Some(true)
                && book.subscribe(&src, &initial.target) == Some(false)
        );
    }
    let profile = db.with_extension("profile");
    std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&profile)
        .and_then(|mut f| std::io::Write::write_all(&mut f, &book.save().unwrap()))?;
    cmd(
        &mut sim,
        save,
        people[0],
        Some(ids[0]),
        b::Action::Save {
            content: content("Исправление: встреча в 11:00."),
        },
    )?;
    cmd(&mut sim, save, people[0], Some(ids[0]), b::Action::Publish)?;
    let expected = sim.world.journal_revision;
    drop(sim);
    drop(book);
    drop(index);
    let mut sim = Sim::open_saved(db, pack()?, brain())?;
    ensure!(sim.world.journal_revision == expected);
    let bytes = std::fs::read(&profile)?;
    let mut book = d::Discovery::restore(save, viewer, &bytes).context("wrong settings")?;
    ensure!(d::Discovery::restore("foreign", viewer, &bytes).is_none());
    let mut index = i::Index::enabled(save);
    let corrected;
    {
        let pages = Pages::read(&sim, save).context("restart")?;
        index.sync(&pages)?;
        let src = Bridge {
            sim: &sim,
            index: &index,
            source: &pages,
        };
        let notices = book.updates(&src).context("offline")?;
        ensure!(
            notices.len() == 1
                && notices[0].target == target(0, 2)
                && notices[0].source_seq == expected as u64
        );
        corrected = notices[0].clone();
        ensure!(
            book.open(&src, Some(&target(1, 1)), &target(0, 1))
                .is_none()
        );
        ensure!(
            book.open(&src, Some(&target(1, 1)), &target(0, 2))
                .is_none()
        );
        let hit = index
            .resolve(
                &pages,
                bridge::viewer(viewer),
                &i::Target {
                    world_id: save.into(),
                    kind: i::Kind::Page,
                    app_id: None,
                    id: corrected.target.id,
                    version: 2,
                },
            )
            .context("not rendered")?;
        ensure!(hit.text.contains("11:00"));
        ensure!(
            book.acknowledge(&src, &corrected) == Some(true)
                && book.acknowledge(&src, &corrected) == Some(false)
        );
    }
    cmd(&mut sim, save, people[0], Some(ids[0]), b::Action::Withdraw)?;
    let withdrawn = sim.world.journal_revision;
    {
        let pages = Pages::read(&sim, save).context("withdrawn")?;
        ensure!(
            book.browse(
                &Bridge {
                    sim: &sim,
                    index: &index,
                    source: &pages
                },
                None,
                d::Order::Popular,
                1
            )
            .is_none()
        );
        index.sync(&pages)?;
        let src = Bridge {
            sim: &sim,
            index: &index,
            source: &pages,
        };
        ensure!(book.open(&src, None, &corrected.target).is_none());
        let missed = d::Discovery::restore(save, viewer, &bytes).unwrap();
        ensure!(missed.updates(&src) == Some(vec![]));
        ensure!(book.outgoing(&src, &target(2, 1)) == Some(vec![]));
        ensure!(book.cancel() && !book.cancel());
    }
    drop(sim);
    let sim = Sim::open_saved(db, pack()?, brain())?;
    ensure!(sim.world.journal_revision == withdrawn);
    let pages = Pages::read(&sim, save).context("restart after withdrawal")?;
    let mut index = i::Index::enabled(save);
    index.sync(&pages)?;
    let src = Bridge {
        sim: &sim,
        index: &index,
        source: &pages,
    };
    ensure!(book.open(&src, None, &corrected.target).is_none());
    println!(
        "{}",
        json!({"seed":seed,"world_id":save,"reader":people[8],"r6_first_page":n_posts,"fixed_r6":fixed,"citation":citation,
      "sites":ids,"popular":pop,"rotate":rotate,"from":target(1,1),"initial":initial,
      "ring":[ids[3],ids[4],ids[5]],"ring_votes":0,"corrected":corrected,
      "withdraw_seq":withdrawn,"commands":27,"replayed":27,"reopens":2})
    );
    Ok(())
}
