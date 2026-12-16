//! Disposable lab only. A bridge from #80's real weekly slot and Judge to the
//! adapter. The deterministic service allocation is a fixture, not adoption.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::{Rng, fnv1a, mix},
    sim::Sim,
    social::reading::{
        Origin, Rule,
        attention::{self, Grant, Memory, Policy, Slot},
    },
    time::SimTime,
    world::World,
};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::{cell::RefCell, collections::BTreeMap, fs, path::Path};

type Links = BTreeMap<u64, BTreeMap<u32, SimTime>>;

#[derive(Default, Serialize, Deserialize)]
struct Summary {
    seed: u64,
    mode: String,
    memory: BTreeMap<u32, Memory>,
    links: Links,
}

thread_local! {
    static RUN:RefCell<Summary>=RefCell::default();
}

fn policy(mode: &str) -> Option<Policy> {
    Some(match mode {
        "A" => Policy::Popular,
        "B" => Policy::Rotate,
        "C" => Policy::Personal,
        "D" => Policy::SecondRead,
        "E" => Policy::FirstAudience,
        "F" => Policy::NoRotation,
        _ => return None,
    })
}

// One real post, exactly one synthetic app. An author's usual outlet unless
// a 1/4 draw sends this work through a different (possibly the same) service.
fn account(seed: u64, author: u32, post: u32) -> (u64, u64) {
    let h = mix(seed ^ 0x87, post as u64);
    let app = 1 + if h % 4 == 0 {
        (h >> 2) % 7
    } else {
        mix(seed, author as u64) % 7
    };
    (app, u64::from(author) * 8 + app)
}

fn outlet(id: u64, post: u32) -> (&'static str, &'static str, i64) {
    match id {
        1 => ("x", "short_text", 2),
        2 => ("threads", "thread", 3),
        3 => ("instagram", "photo", 3),
        4 => ("tiktok", "short_video", 1),
        5 if post % 4 == 0 => ("youtube", "short_video", 2),
        5 => ("youtube", "long_video", 6),
        6 => ("telegram", "channel", 2),
        7 => ("discord", "thread", 4),
        _ => unreachable!(),
    }
}

fn favorite(seed: u64, reader: u32) -> &'static str {
    ["daily life", "fitness", "food", "the city", "work", "humor"]
        .into_iter()
        .max_by_key(|t| {
            Rng::keyed(seed, &[0x1A80, reader as u64, fnv1a(t.as_bytes())]).range(0, 51)
        })
        .unwrap()
}

fn select(w: &World, reader: u32, week: SimTime, start: SimTime) -> Option<(u32, i64)> {
    // Explicit opt-out only in the new layer. Stock decisions are not suppressed.
    if reader % 7 == 0 {
        return None;
    }
    RUN.with_borrow_mut(|run| {
        let slot = Slot {
            reader,
            week,
            start,
            policy: policy(&run.mode).unwrap(),
        };
        let links = &run.links;
        let record = attention::choose(w, slot, run.memory.entry(reader).or_default(), |p, at| {
            let (app_id, account_id) = account(w.seed, p.author, p.id);
            let followers = links.get(&account_id);
            let following = followers
                .and_then(|m| m.get(&reader))
                .is_some_and(|t| *t <= at);
            let followers_known =
                Some(followers.map_or(0, |m| m.values().filter(|t| **t <= at).count() as u32));
            Some(Grant {
                app_id,
                account_id,
                owner_id: p.author,
                post_id: p.id,
                created_minute: p.at,
                expires_minute: None,
                cost_minutes: outlet(app_id, p.id).2,
                followers_known,
                following,
                can_follow: !w.residents[&reader].following.contains(&p.author)
                    && w.residents[&p.author].followers < u32::MAX,
            })
        })
        .expect("duplicate or invalid weekly slot");
        let medium = record.read.as_ref().map(|x| outlet(x.app_id, x.post_id));
        println!(
            "{}",
            json!({"reader":reader,"week":week,"start":start,
            "favorite":favorite(w.seed,reader),"choice":record,"medium":medium})
        );
        record
            .read
            .filter(|x| x.request_follow)
            .map(|x| (x.post_id, x.cost_minutes))
    })
}

fn confirmed(origin: &Origin, at: SimTime) {
    RUN.with_borrow_mut(|run| {
        let (_, id) = account(run.seed, origin.author, origin.post);
        let old = run.links.entry(id).or_default().insert(origin.reader, at);
        assert!(old.is_none(), "duplicate confirmed subscription");
    });
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(args.len() == 5, "DB SEED OFF|A|B|C|D|E|F full|first|resume");
    let db = Path::new(&args[1]);
    let seed = args[2].parse::<u64>()?;
    let mode = &args[3];
    let phase = args[4].as_str();
    let summary = db.with_extension("private.json");
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    ensure!(mode == "OFF" || policy(mode).is_some(), "bad policy");
    let mut sim = match phase {
        "full" | "first" => {
            ensure!(
                !db.exists() && !summary.exists(),
                "requires a fresh disposable path"
            );
            RUN.replace(Summary {
                seed,
                mode: mode.clone(),
                ..Default::default()
            });
            Sim::create(db, pack, seed, 60, brain)?
        }
        "resume" => {
            ensure!(
                db.is_file() && summary.is_file(),
                "missing synthetic checkpoint"
            );
            let state: Summary = serde_json::from_slice(&fs::read(&summary)?)?;
            ensure!(
                state.seed == seed && state.mode == *mode,
                "wrong checkpoint"
            );
            RUN.replace(state);
            let s = Sim::open_saved(db, pack, brain)?;
            ensure!(
                s.world.seed == seed && s.world.now == s.world.start.plus_days(45),
                "wrong world/day"
            );
            s
        }
        _ => bail!("bad phase"),
    };
    // Do not let a user's shell select an unrelated mode.
    sim.reading = Default::default();
    if mode != "OFF" {
        sim.reading.rule = Some(Rule::Personal); // #80's time-safe reflection
        sim.reading.lab87 = Some(select);
        sim.reading.confirmed87 = Some(confirmed);
    }
    sim.run_until(
        sim.world
            .start
            .plus_days(if phase == "first" { 45 } else { 90 }),
    )?;
    drop(sim);
    if phase == "first" {
        fs::write(summary, RUN.with_borrow(serde_json::to_vec)?)?;
    }
    Ok(())
}
