use aiworld_core::{
    localization::{Language, Translation, analyze},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use aiworld_server::{Config, build_app_with_world_id};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{
    path::{Path, PathBuf},
    time::Instant,
};

const PACK: &str = "data/world/kyiv-2019";

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn controlled(db: &Path, seed: u64, control: bool) -> Result<()> {
    let mut s = Sim::create(db, Pack::load(Path::new(PACK))?, seed, 24, brain())?;
    let start = s.world.now;
    let messages = [
        "Київ · Севріна: Мастерская не открыта. Ціна: 12,45 ₴",
        "Warszawa · Ейна: Pracownia jest otwarta. Cena: 18 zł",
        "Варшава · Йон: Мастерская открыта. Цена: 1,200 PLN",
        "Київ · Фейка: <img src=x onerror=alert(1)>",
        "Варшава · Łęna O’Пір: Майстерня не відкрита. Cena: 003.50 zł",
        "Kyiv · Yźra: Pracownia nie jest otwarta. Цена: 73 UAH",
    ];
    let actors: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.alive && r.age(start) >= 18)
        .map(|r| r.id)
        .take(8)
        .collect();
    ensure!(actors.len() == 8);
    let a = s.act_now(
        actors[0],
        "private",
        vec![Primitive::Message {
            to: actors[1],
            text: "Київ · Закрита: Майстерня відкрита. Ціна: 777 ₴".into(),
        }],
        start,
    )?;
    ensure!(a[0].ok && !a[0].effects.is_empty());
    if !control {
        for (idx, body) in messages.into_iter().enumerate() {
            let author = actors[idx];
            let a = s.act_now(
                author,
                "notice",
                vec![Primitive::Post {
                    text: body.into(),
                    topic: "community".into(),
                }],
                start,
            )?;
            let post = s.world.posts.last().unwrap();
            ensure!(a[0].ok && post.text == body && post.author == author);
            println!(
                "{}",
                json!({"seed":seed,"author":author,"post":post.id,"source_seq":s.store.localization_revision(start.0),
                "at":post.at.0,"publish_minutes":a[0].minutes,"amount_minor":a[0].cash_delta_for(author)})
            );
        }
    }
    drop(s);
    let old = Sim::open_saved(db, Pack::load(Path::new(PACK))?, brain())?;
    ensure!(old.world.posts.len() == if control { 0 } else { messages.len() });
    Ok(())
}

fn natural(db: &Path) -> Result<()> {
    let s = Sim::open_saved(db, Pack::load(Path::new(PACK))?, brain())?;
    let journal = s.store.load_events()?;
    let before = s.world.digest();
    let mut fixed = 0;
    let mut city = 0;
    let mut kyiv = 0;
    let mut warsaw = 0;
    let mut missing = 0;
    let mut costs = Vec::new();
    for pass in 0..31 {
        let began = Instant::now();
        for p in &s.world.posts {
            ensure!(p.at <= s.world.now);
            let r = analyze(&p.text);
            let answer = r.translate(Language::Uk, true);
            if pass == 0 {
                ensure!(r.translate(Language::Uk, false) == Translation::Unavailable);
                match answer {
                    Translation::Translated { text, .. } => {
                        let round = analyze(&text);
                        let Translation::Translated { text: original, .. } =
                            round.translate(Language::Ru, true)
                        else {
                            anyhow::bail!("round trip failed")
                        };
                        ensure!(original == p.text && round.region() == r.region());
                        match r.rule() {
                            "fixed" => fixed += 1,
                            "city" => {
                                city += 1;
                                match r.region().unwrap() {
                                    aiworld_core::localization::Region::Kyiv => kyiv += 1,
                                    aiworld_core::localization::Region::Warsaw => warsaw += 1,
                                }
                            }
                            _ => anyhow::bail!("unexpected natural template"),
                        }
                    }
                    Translation::Unsupported => missing += 1,
                    _ => anyhow::bail!("unexpected refusal"),
                }
            }
            std::hint::black_box(r.languages());
        }
        if pass > 0 {
            costs.push(began.elapsed().as_nanos());
        }
    }
    costs.sort();
    ensure!(fixed + city + missing == s.world.posts.len() && !s.world.posts.is_empty());
    ensure!(before == s.world.digest() && journal == s.store.load_events()?);
    println!(
        "{}",
        json!({"seed":s.world.seed,"posts":s.world.posts.len(),"A":0,"B":fixed,"C":fixed+city,"unknown":missing,
          "kyiv":kyiv,"warsaw":warsaw,"events":journal.len(),"digest":format!("{before:016x}"),"scan_ns":costs[15]})
    );
    Ok(())
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() >= 3,
        "prepare|control DB SEED; natural DB; serve DB SAVE_ID"
    );
    let db = PathBuf::from(&args[2]);
    match args[1].as_str() {
        "prepare" | "control" => controlled(&db, args[3].parse()?, args[1] == "control")?,
        "natural" => natural(&db)?,
        "serve" => {
            ensure!(std::env::var("AIWORLD_MIND").as_deref() == Ok("mock"));
            let (router, _) = build_app_with_world_id(
                &Config {
                    db,
                    pack: PACK.into(),
                    static_dir: Some("viewer".into()),
                },
                Some(args[3].clone()),
            )?;
            let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await?;
            println!("http://{}", listener.local_addr()?);
            axum::serve(listener, router).await?;
        }
        _ => anyhow::bail!("unknown mode"),
    }
    Ok(())
}
