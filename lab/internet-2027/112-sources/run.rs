use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    sources::*,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    time::Instant,
};

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn reopen(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, brain())
}
fn access(world: &str, actor: u32) -> Access<'_> {
    Access {
        active_world: world,
        actor,
        public: &|_| true,
    }
}
fn confirm(
    s: &mut Sim,
    world: &str,
    actor: u32,
    r: &Reference,
    payload: Operation,
) -> Result<ResultInfo> {
    let h = Admission {
        viewer: access(world, actor),
        free_minutes: 30,
        approves: &|_| true,
    };
    let rev = s.world.sources.revision();
    let c = Command {
        actor,
        world_id: world.into(),
        expected_minute: s.world.now.0,
        expected_revision: rev,
        request_id: format!("request:{rev}:{actor}"),
        target: r.clone(),
        payload,
    };
    let reply = s.confirm_source(&h, c.clone())?;
    ensure!(
        s.confirm_source(&h, c)? == reply,
        "Повтор создал иной результат"
    );
    ensure!(reply.amount_minor == 0);
    Ok(reply)
}
fn op(
    s: &mut Sim,
    world: &str,
    actor: u32,
    r: &Reference,
    payload: Operation,
) -> Result<ResultInfo> {
    let reply = confirm(s, world, actor, r, payload)?;
    ensure!(reply.accepted, "Неожиданный отказ: {reply:?}");
    Ok(reply)
}
fn step(s: &mut Sim, minutes: i64) -> Result<()> {
    s.run_until(s.world.now.plus_minutes(minutes))?;
    Ok(())
}
fn release(s: &mut Sim, world: &str, actor: u32, body: &str, origin: Origin) -> Result<Reference> {
    let a = s.act_now(
        actor,
        "Симуляция · открытая запись",
        vec![Primitive::Post {
            text: body.into(),
            topic: "мастерская".into(),
        }],
        s.world.now,
    )?;
    ensure!(a[0].ok, "Отказ публикации: {}", a[0].note);
    let r = s.own_publication(world, actor, s.world.post_count).unwrap();
    step(s, a[0].minutes)?;
    op(s, world, actor, &r, Operation::Attribute { origin })?;
    Ok(r)
}

fn balance(s: &Sim) -> i64 {
    s.world.residents.values().map(|r| r.cash_minor).sum()
}

fn run(seed: u64, dir: &Path) -> Result<Value> {
    let world = &format!("sim-{seed}");
    let path = dir.join("world.db");
    let counter = dir.join("not-delivered.db");
    let empty = dir.join("no-publication.db");
    let mut s = Sim::create(&path, pack()?, seed, 32, brain())?;
    let money = balance(&s);
    let start = s.world.now;
    s.fork(&empty, None)?;
    let original =
        format!("Симуляция · выпуск {seed}: у мастерской №20 есть кружок, стоит подписаться.");
    let root = release(
        &mut s,
        world,
        1,
        &original,
        Origin::Primary {
            subject: 20,
            supports: true,
        },
    )?;
    let mut no_publication = reopen(&empty)?;
    ensure!(!confirm(&mut no_publication, world, 15, &root, Operation::Read)?.accepted);
    ensure!(
        no_publication
            .source_path(&access(world, 15), &root)
            .is_err()
    );
    drop(no_publication);
    let mut editions = vec![root.clone()];
    let mut body = original.clone();
    for actor in 2..=11 {
        let parent = editions.last().unwrap().clone();
        op(&mut s, world, actor, &parent, Operation::Read)?;
        step(&mut s, 2)?;
        let origin = if (actor as u64 + seed) % 2 == 0 {
            body = format!("«{body}»");
            Origin::Quote { parent }
        } else {
            body = format!("Выпуск {actor}: пересказываю новость о наборе в мастерскую №20.");
            Origin::Retelling { parent }
        };
        editions.push(release(&mut s, world, actor, &body, origin)?);
    }
    let reader = access(world, 15);
    let trace = s.source_path(&reader, editions.last().unwrap()).unwrap();
    ensure!(trace.len() == 11);
    let digest = s.world.digest();
    ensure!(s.source_opinion(&reader, &root).unwrap().choice == Choice::Unread);
    ensure!(s.world.digest() == digest);
    op(&mut s, world, 14, &root, Operation::Read)?;
    let mut read_seqs = vec![];
    for p in &editions {
        read_seqs.push(op(&mut s, world, 15, p, Operation::Read)?.revision);
        step(&mut s, 2)?;
    }
    let initial = s.source_opinion(&reader, &root).unwrap();
    ensure!(initial.for_count == 1 && initial.against_count == 0);
    let witness = release(
        &mut s,
        world,
        12,
        &original,
        Origin::Witness {
            claim: root.clone(),
            supports: true,
        },
    )?;
    op(&mut s, world, 17, &root, Operation::Read)?;
    step(&mut s, 2)?;
    op(&mut s, world, 17, &witness, Operation::Read)?;
    ensure!(
        s.source_opinion(&access(world, 17), &root)
            .unwrap()
            .for_count
            == 1
    );
    step(&mut s, 2)?;
    let separate = s.source_opinion(&access(world, 17), &root).unwrap();
    ensure!(separate.for_count == 2);
    let correction = release(
        &mut s,
        world,
        1,
        "Исправление: мастерская не проводит занятия, подписка не нужна.",
        Origin::Correction {
            parent: root.clone(),
            supports: false,
        },
    )?;
    ensure!(s.source_opinion(&reader, &root).unwrap() == initial);
    s.fork(&counter, None)?;
    let corrected_read = op(&mut s, world, 15, &correction, Operation::Read)?;
    ensure!(s.source_opinion(&reader, &root).unwrap() == initial);
    step(&mut s, corrected_read.cost_minutes)?;
    let new = s.source_opinion(&reader, &root).unwrap();
    let before = s.world.digest();
    drop(s);
    let mut s = reopen(&path)?;
    ensure!(before == s.world.digest() && s.source_opinion(&reader, &root).unwrap() == new);
    let old = s.source_opinion(&access(world, 14), &root).unwrap();
    let unread = s.source_opinion(&access(world, 16), &root).unwrap();
    ensure!(
        old.choice == Choice::Follow
            && new.choice == Choice::Decline
            && unread.choice == Choice::Unread
    );
    let audience = s.world.residents[&20].followers;
    let acted = op(&mut s, world, 14, &root, Operation::Decide)?;
    let declined = op(&mut s, world, 15, &root, Operation::Decide)?;
    let untouched = confirm(&mut s, world, 16, &root, Operation::Decide)?;
    ensure!(acted.followed == Some(20) && declined.followed.is_none() && !untouched.accepted);
    ensure!(s.world.residents[&20].followers == audience + 1);
    let mut alt = reopen(&counter)?;
    step(&mut alt, 2)?;
    op(&mut alt, world, 14, &root, Operation::Decide)?;
    let alternate = op(&mut alt, world, 15, &root, Operation::Decide)?;
    ensure!(alternate.followed == Some(20) && alt.world.residents[&20].followers == audience + 2);
    step(&mut alt, 2)?;
    step(&mut s, 2)?;
    ensure!(balance(&s) == money && balance(&alt) == money && s.world.now == alt.world.now);
    let elapsed = s.world.now.0 - start.0;
    // The extra read by resident 14 overlaps reader 15's first read.
    // Declining takes one minute in parallel with 14's two-minute follow.
    let minutes = elapsed + 2 + declined.cost_minutes;
    let final_digest = s.world.digest();
    let count = s.world.sources.revision();
    drop(s);
    let mut s = reopen(&path)?;
    ensure!(s.world.digest() == final_digest && s.world.residents[&14].following.contains(&20));
    ensure!(
        !s.world.residents[&15].following.contains(&20)
            && !s.world.residents[&16].following.contains(&20)
    );
    let first_day = s.world.now;
    s.run_until(first_day.plus_days(14))?;
    let digest = s.world.digest();
    let revision = s.world.sources.revision();
    drop(s);
    let s = reopen(&path)?;
    ensure!(s.world.digest() == digest && s.source_opinion(&reader, &root).unwrap() == new);
    let authors = editions
        .iter()
        .map(|p| p.author)
        .collect::<std::collections::BTreeSet<_>>()
        .len();
    // Compare on these exact 12 delivered links, with identical scoring.
    // A treats all editions as independent; B takes the last per byline.
    let last = s.source_path(&reader, &correction).unwrap().pop().unwrap();
    let deliveries = trace
        .iter()
        .chain(std::iter::once(&last))
        .collect::<Vec<_>>();
    let by_author = deliveries
        .iter()
        .map(|p| (p.target.author, p.supports))
        .collect::<std::collections::BTreeMap<_, _>>();
    let score = |yes: usize, n: usize| 100 * (yes + 1) / (n + 2);
    let a = score(
        deliveries.iter().filter(|p| p.supports).count(),
        deliveries.len(),
    );
    let b = score(
        by_author.values().filter(|yes| **yes).count(),
        by_author.len(),
    );
    ensure!(a > 50 && b > 50 && new.index.is_some_and(|v| v < 50));
    let evidence = json!({
        "world_id":world,"seed":seed,"source_seq":root.source_seq,"target_ref":root,
        "public_chain":trace,"reads_15":read_seqs,"old_only_14":old,
        "before":initial,"correction":correction,"receipt_15":corrected_read,
        "all_deliveries_a":a,"last_by_author_b":b,
        "after":new,"unread_16":unread,"independent_17":separate,
        "decisions":[acted,declined,untouched],"without_delivery_15":alternate,
        "followers_20":{"before":audience,"after":audience+1,"without_delivery":audience+2}
    });
    std::fs::write(
        dir.join("trace.json"),
        serde_json::to_vec_pretty(&evidence)?,
    )?;
    Ok(
        json!({"seed":seed,"first_a":editions.len(),"authors_b":authors,"roots_c":initial.for_count,
        "all_after_a":a,"author_after_b":b,
        "independent":separate.for_count,"old":old.index,"new":new.index,"unread":unread.index,
        "positive":acted.followed,"negative":declined.followed,"omit":alternate.followed,
        "cash_delta":balance(&alt)-money,"minutes":elapsed,"person_minutes":minutes,
        "events":count,"digest":format!("{final_digest:016x}"),"continued":revision,
        "continued_digest":format!("{digest:016x}")}),
    )
}

fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let dest = PathBuf::from(args.next().expect("new output directory"));
    std::fs::create_dir(&dest)?;
    let mut total = 0;
    for raw in args {
        let seed = raw.parse::<u64>()?;
        let mut pairs = Vec::new();
        let start = Instant::now();
        for run_id in ["a", "aa"] {
            let dir = dest.join(format!("{seed}-{run_id}"));
            std::fs::create_dir(&dir)?;
            pairs.push(run(seed, &dir)?);
        }
        ensure!(pairs[0] == pairs[1], "Повтор изменил результат");
        ensure!(
            std::fs::read(dest.join(format!("{seed}-a/trace.json")))?
                == std::fs::read(dest.join(format!("{seed}-aa/trace.json")))?
        );
        let ms = start.elapsed().as_millis();
        println!("{}", json!({"result":pairs[0],"pair_ms":ms}));
        total += 1;
    }
    ensure!(total > 0, "Нет семян");
    Ok(())
}
