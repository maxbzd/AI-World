//! Same native #80 feed, author, words and initial save in both arms.
//! The sole intervention is suppressing cultural provenance when the author publishes.
use aiworld_core::{
    culture::{Channel, Receipt},
    events::Event,
    life::Choice,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    social::reading::Rule,
};
use anyhow::{Result, ensure};
use std::{env, path::Path};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    ensure!(args.len() == 3, "usage: culture175_read NEW_DIR SEED");
    let dir = Path::new(&args[1]);
    let seed = args[2].parse::<u64>()?;
    std::fs::create_dir(dir)?;
    let base = dir.join("initial.db");
    let mut s = Sim::create(&base, pack()?, seed, 64, brain())?;
    let t = s.world.now;
    s.god(
        vec![1],
        vec![GodOp::SetAge { years: 34 }, GodOp::SetFollowers { n: 125000 }],
        "Синтетический контроль: популярный автор",
    )?;
    s.culture_enabled = true;
    let drill = Choice {
        activity: "practice".into(),
        subject: "fitness".into(),
        ..Default::default()
    };
    ensure!(s.act_now(1, "Тренировка", vec![drill.primitive()], t)?[0].ok);
    ensure!(s.world.culture.carriers.contains_key(&1));
    s.run_until(t.plus_minutes(180))?;

    let mut observed = vec![];
    for tag in [false, true] {
        let db = dir.join(if tag { "marked.db" } else { "untagged.db" });
        s.fork(&db, None)?;
        let mut x = Sim::open_saved(&db, pack()?, brain())?;
        let now = x.world.now;
        let post = x.world.next_post_id();
        x.culture_enabled = tag;
        let publish = Primitive::Post {
            text: "Звичай: Після бігу передаємо естафету".into(),
            topic: "fitness".into(),
        };
        ensure!(x.act_now(1, "Открытая форма", vec![publish], now)?[0].ok);
        x.culture_enabled = true;
        x.reading.rule = Some(Rule::Popular);
        x.run_until(t.plus_days(28))?;
        drop(x);
        let x = Sim::open_saved(&db, pack()?, brain())?;
        let mut native_reads = vec![];
        let mut heard = vec![];
        let mut practices = vec![];
        for (i, (_, event)) in x.store.load_events()?.into_iter().enumerate() {
            let Event::ActionResolved { id, actions, .. } = event else { continue };
            for a in actions {
                if a.follow_origin.as_ref().is_some_and(|o| o.post == post && o.author == 1) {
                    native_reads.push((i + 1, id));
                }
                let read_this = |channel: &Channel| matches!(channel, Channel::PublicReading { post: p, .. } if *p == post);
                match a.culture.as_ref() {
                    Some(Receipt::Heard { contact, .. }) if read_this(&contact.channel) => {
                        heard.push((i + 1, id));
                    }
                    Some(Receipt::Adopt { heard: at, old, .. }) if read_this(&old.channel) => {
                        ensure!(heard.contains(&(*at as usize, id)), "practice without matching prior read");
                        practices.push((i + 1, id));
                    }
                    _ => {}
                }
            }
        }
        ensure!(tag || (heard.is_empty() && practices.is_empty()));
        ensure!(heard.iter().all(|h| native_reads.contains(h)));
        println!("{}", serde_json::json!({
            "seed": seed, "tag": tag, "post": post,
            "native_read_follow": native_reads, "heard": heard,
            "practice_after_read": practices,
        }));
        observed.push((native_reads.len(), heard.len()));
    }
    ensure!(
        observed[0].0 > 0 && observed[1].0 > 0 && observed[1].1 > 0,
        "no positive native read on this seed; retain both rows"
    );
    Ok(())
}
