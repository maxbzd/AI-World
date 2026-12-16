use aiworld_core::{
    index::{r6::Archive, *},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::{collections::BTreeSet, path::Path, time::Instant};
#[path = "fixture.rs"]
mod fixture;

fn rss() -> Option<u64> {
    std::fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find(|l| l.starts_with("VmHWM:"))?
        .split_whitespace()
        .nth(1)?
        .parse()
        .ok()
}

fn measure(idx: &mut Index, c: &fixture::Corpus) -> (Work, u128) {
    c.reads.set(0);
    let start = Instant::now();
    let w = idx.sync(c).unwrap();
    let us = start.elapsed().as_micros();
    assert_eq!(c.reads.get(), w.retokenized);
    (w, us)
}

fn audit(idx: &Index, c: &fixture::Corpus, query: Option<&str>) -> usize {
    let direct: Vec<_> = c
        .docs
        .iter()
        .filter(|(_, d)| {
            d.visible(c.now, c.revision.get())
                && query.is_none_or(|q| {
                    q.split_whitespace()
                        .all(|word| d.tokens().contains(&word.to_lowercase()))
                })
        })
        .collect();
    let mut cursor = None;
    let mut offset = 0;
    loop {
        let page = idx
            .page(c, Viewer::Resident(2), query, cursor, 173)
            .unwrap();
        if page.is_empty() {
            break;
        }
        for hit in page {
            let (k, d) = direct[offset];
            assert_eq!(hit.target.key(), *k);
            assert_eq!(hit.target, d.meta.target);
            assert_eq!(hit.title, d.title);
            assert_eq!(hit.text, d.body);
            assert_eq!(hit.language, d.meta.language);
            assert_eq!(hit.published_minute, d.meta.published_minute);
            assert_eq!(hit.source_seq, d.meta.source_seq);
            cursor = Some(*k);
            offset += 1;
        }
    }
    assert_eq!(offset, direct.len());
    offset
}

fn bench(seed: u64) {
    let mut c = fixture::Corpus::new(seed, 10_000);
    let mut idx = Index::enabled(&c.world);
    let mut ever_public = BTreeSet::new();
    let mut suspended = BTreeSet::new();
    let mut before_suspension = BTreeSet::new();
    for (i, stage) in [
        "initial",
        "repeat",
        "sparse",
        "minute",
        "community",
        "restore",
    ]
    .into_iter()
    .enumerate()
    {
        match stage {
            "sparse" => c.edit(seed),
            "minute" => c.now += 1,
            "community" => {
                for (k, d) in &mut c.docs {
                    if k.kind == Kind::Comment && d.meta.public_context {
                        suspended.insert(*k);
                        d.meta.public_context = false;
                    }
                }
                c.bump();
            }
            "restore" => {
                for k in &suspended {
                    c.docs.get_mut(k).unwrap().meta.public_context = true;
                }
                c.bump();
            }
            _ => (),
        }
        let mut full = Index::enabled(&c.world);
        let ((a, aus), (b, bus)) = if (seed + i as u64) % 2 == 0 {
            (measure(&mut full, &c), measure(&mut idx, &c))
        } else {
            let delta = measure(&mut idx, &c);
            (measure(&mut full, &c), delta)
        };
        assert!(idx == full, "posting mismatch at {stage}");
        let n = audit(&idx, &c, None);
        assert!(n > 0 && a.retokenized == n);
        if stage == "repeat" {
            assert_eq!(b, Work::default());
        }
        if stage == "sparse" {
            assert!(b.retokenized <= 100 && b.retokenized < n);
        }
        let current: BTreeSet<_> = c
            .docs
            .iter()
            .filter(|(_, d)| d.visible(c.now, c.revision.get()))
            .map(|(k, _)| *k)
            .collect();
        let stale = ever_public.difference(&current).count();
        let count_by_title = c
            .docs
            .iter()
            .filter(|(k, _)| current.contains(k))
            .map(|(_, d)| &d.title)
            .collect::<BTreeSet<_>>()
            .len();
        if stage == "minute" {
            before_suspension = current.clone();
        }
        if stage == "community" {
            assert!(stale > 0 && b.removed > 0);
            assert!(current.iter().all(|k| k.kind != Kind::Comment));
        }
        if stage == "restore" {
            assert_eq!(current, before_suspension);
        }
        ever_public.extend(current);
        let probes = [
            "КЛУБ 1",
            "МАЙСТЕРНЯ",
            "город тема7",
            "Уточнение",
            "запис9999",
            "заперто108",
        ]
        .map(|q| audit(&idx, &c, Some(q)));
        assert!(probes[0] > 1 && probes[1] > 0 && probes[5] == 0);
        println!(
            "{}",
            json!({"seed":seed,"stage":stage,"documents":c.docs.len(),"public":n,
            "sparse_retokenized":b.retokenized,"removed":b.removed,"full_us":aus,"sync_us":bus,
            "title_only":count_by_title,"stale_if_append":stale,"queries":probes,"process_hwm_kib":rss()})
        );
    }
}

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn open(p: &Path) -> Result<Sim> {
    Sim::open_saved(p, pack()?, brain())
}
fn rev(sim: &Sim) -> Result<u64> {
    Ok(sim
        .store
        .event_counts()?
        .iter()
        .map(|(_, n)| *n as u64)
        .sum())
}
fn archive<'a>(s: &'a Sim, id: &'a str) -> Result<Archive<'a>> {
    Archive::new(s, id, rev(s)?).context("unavailable R6 snapshot")
}
fn funds(s: &Sim) -> Vec<(u32, i64)> {
    s.world
        .residents
        .iter()
        .map(|(k, r)| (*k, r.cash_minor))
        .collect()
}
fn query(idx: &Index, s: &Sim, id: &str, who: u32, q: &str) -> Result<Vec<Target>> {
    let a = archive(s, id)?;
    let before = (s.world.digest(), s.world.now, funds(s), rev(s)?);
    let hits = idx
        .page(&a, Viewer::Resident(who), Some(q), None, 512)
        .unwrap();
    let mut keys = Vec::new();
    for h in hits {
        let repeat = idx
            .resolve(&a, Viewer::Resident(who), &h.target)
            .context("open")?;
        ensure!(repeat == h);
        keys.push(h.target);
    }
    ensure!(before == (s.world.digest(), s.world.now, funds(s), rev(s)?));
    Ok(keys)
}

fn world(seed: u64, out: &Path, stock: &Path) -> Result<()> {
    ensure!(!out.exists(), "use an unused path");
    std::fs::create_dir_all(out)?;
    let a = out.join("legacy.db");
    let b = out.join("copy.db");
    std::fs::copy(stock, &a)?;
    let old = open(&a)?;
    ensure!(
        old.world.seed == seed && old.world.residents.len() == 24,
        "bad baseline"
    );
    // A copy with a bad clock must not be silently reinitialized.
    let corrupt = out.join("broken.db");
    old.fork(&corrupt, None)?;
    let db = rusqlite::Connection::open(&corrupt)?;
    ensure!(db.execute("UPDATE meta SET value='broken' WHERE key='now'", [])? == 1);
    drop(db);
    ensure!(open(&corrupt).is_err());
    let journal = old.store.load_events()?;
    let expected = old.world.digest();
    let (mut off_us, mut on_us, mut read_us) = (0, 0, 0);
    let mut natural = 0;
    for mode in ["off", "on"] {
        let path = out.join(format!("{mode}.db"));
        let mut s = Sim::create(&path, pack()?, seed, 24, brain())?;
        s.chunk_days = Some(7);
        s.prefetch = 5;
        let start = Instant::now();
        s.run_until(s.world.now.plus_days(14))?;
        let elapsed = start.elapsed().as_micros();
        let view = archive(&s, mode)?;
        if mode == "off" {
            off_us = elapsed;
            let mut idx = Index::default();
            ensure!(
                idx.sync(&view).is_err()
                    && idx.page(&view, Viewer::Observer, None, None, 512).is_err()
            );
        } else {
            on_us = elapsed;
            let mut idx = Index::enabled(mode);
            let t = Instant::now();
            let frame = archive(&s, mode)?;
            let w = idx.sync(&frame).unwrap();
            let found = idx.page(&frame, Viewer::Observer, None, None, 512).unwrap();
            read_us = t.elapsed().as_micros();
            natural = found.len();
            ensure!(
                natural > 0
                    && natural == w.retokenized
                    && natural == s.world.posts.iter().filter(|p| p.at <= s.world.now).count()
            );
            for hit in found {
                let p = s
                    .world
                    .posts
                    .iter()
                    .find(|p| p.id as u64 == hit.target.id)
                    .context("post")?;
                ensure!(p.text == hit.text && p.topic == hit.title);
                let (time, event) = &journal[hit.source_seq as usize - 1];
                ensure!(
                    time.0 == hit.published_minute
                        && matches!(event,aiworld_core::events::Event::ActionResolved {id,..} if *id==p.author)
                );
            }
            ensure!(idx.sync(&view).unwrap() == Work::default());
            ensure!(
                idx.page(&archive(&old, "legacy")?, Viewer::Observer, None, None, 512)
                    .is_err()
            );
        }
        ensure!(
            s.world.digest() == expected
                && s.store.load_events()? == journal
                && funds(&s) == funds(&old)
        );
    }
    let world = "index108.copy";
    old.fork(&b, None)?;
    let mut stale = open(&b)?;
    let previous = rev(&stale)?;
    stale.store.begin()?;
    ensure!(Archive::new(&stale, world, previous).is_none());
    stale.store.rollback()?;
    let first = *stale.world.residents.keys().next().context("roster")?;
    // Synthetic marker only; no real person or file is used.
    stale.world.residents.get_mut(&first).unwrap().real = true;
    ensure!(Archive::new(&stale, world, previous).is_none());
    stale.world.residents.get_mut(&first).unwrap().real = false;
    ensure!(Archive::new(&stale, world, previous).is_some());
    let mut s = open(&b)?;
    let now = s.world.now;
    let before = funds(&s);
    let adults: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.alive && r.age(now) >= 18)
        .map(|r| r.id)
        .collect();
    let (author, reader) = adults
        .iter()
        .find_map(|&a| {
            adults
                .iter()
                .find(|&&r| {
                    a != r
                        && !s.world.residents[&r].following.contains(&a)
                        && !s.world.residents[&r].relations.contains_key(&a)
                        && !s.world.residents[&r].threads.contains_key(&a)
                        && s.world.residents[&a].posts_today(now) < s.pack.social.max_posts_per_day
                })
                .map(|&r| (a, r))
        })
        .context("need unacquainted pair")?;
    // The private control goes to a third party, not the stranger.
    let witness = *adults
        .iter()
        .find(|&&id| id != author && id != reader)
        .context("third person")?;
    let mut idx = Index::enabled(world);
    idx.sync(&archive(&s, world)?).unwrap();
    let public = "меридиан108";
    let private = "закрыто108";
    let future = "завтра108";
    ensure!(query(&idx, &s, world, reader, public)?.is_empty());
    let sent = s.act_now(
        author,
        "игровой опыт",
        vec![
            Primitive::Message {
                to: witness,
                text: private.into(),
            },
            Primitive::Post {
                text: format!("Відкритий гурток {public}"),
                topic: "Город".into(),
            },
        ],
        now,
    )?;
    ensure!(
        sent.len() == 2
            && sent.iter().all(|x| x.ok)
            && sent[0]
                .effects
                .iter()
                .any(|(_, d)| matches!(d,Delta::Message{to,text} if *to==witness && text==private))
    );
    let source = rev(&s)?;
    ensure!(Archive::new(&stale, world, source - 1).is_none());
    let refreshed = archive(&s, world)?;
    ensure!(
        idx.page(&refreshed, Viewer::Observer, None, None, 512)
            .is_err()
    );
    ensure!(idx.sync(&refreshed).unwrap().retokenized == 1);
    let hits = query(&idx, &s, world, reader, public)?;
    ensure!(hits.len() == 1 && query(&idx, &s, world, reader, private)?.is_empty());
    let pin = hits[0].clone();
    ensure!(
        idx.resolve(&refreshed, Viewer::Resident(reader), &pin)
            .unwrap()
            .source_seq
            == source
    );
    let recipient = s
        .world
        .posts
        .iter()
        .find(|p| u64::from(p.id) == pin.id)
        .context("source")?
        .author;
    ensure!(
        recipient == author
            && !s.world.residents[&reader].following.contains(&recipient)
            && !s.world.residents[&reader].relations.contains_key(&author)
            && !s.world.residents[&reader].threads.contains_key(&author)
            && query(&idx, &s, world, witness, private)?.is_empty()
    );
    // Explicit scripted intervention, NOT an automatic effect of looking up a result.
    let follow = s.act_now(
        reader,
        "проверить автора найденной записи",
        vec![Primitive::Follow { who: recipient }],
        now,
    )?;
    ensure!(
        follow.len() == 1 && follow[0].ok && s.world.residents[&reader].following.contains(&author)
    );
    let followed = rev(&s)?;
    let scheduled = s.act_now(
        reader,
        "проверить границу времени",
        vec![Primitive::Post {
            text: future.into(),
            topic: "Клуб".into(),
        }],
        now.plus_minutes(1),
    )?;
    ensure!(scheduled.len() == 1 && scheduled[0].ok);
    let last = rev(&s)?;
    let mut fresh = Index::enabled(world);
    drop(s);
    let mut s = open(&b)?;
    ensure!(
        s.world.now == now
            && s.world.residents[&reader].following.contains(&author)
            && funds(&s) == before
    );
    fresh.sync(&archive(&s, world)?).unwrap();
    ensure!(
        query(&fresh, &s, world, reader, public)? == hits
            && query(&fresh, &s, world, reader, private)?.is_empty()
            && query(&fresh, &s, world, reader, future)?.is_empty()
    );
    ensure!(
        s.world
            .posts
            .iter()
            .any(|p| p.text == future && p.at > s.world.now)
    );
    s.run_until(now.plus_minutes(1))?;
    fresh.sync(&archive(&s, world)?).unwrap();
    ensure!(query(&fresh, &s, world, reader, future)?.len() == 1);
    fresh.disable();
    ensure!(
        fresh
            .resolve(&archive(&s, world)?, Viewer::Observer, &pin)
            .is_none()
    );
    ensure!(old.world.digest() == expected && old.store.load_events()? == journal);
    println!(
        "{}",
        json!({"seed":seed,"stage":"world","legacy_events":journal.len(),"public_posts":natural,
        "off_sim_us":off_us,"on_sim_us":on_us,"archive_index_and_list_us":read_us,"before_digest":format!("{expected:016x}"),
        "actor":author,"reader":reader,"dm_recipient":witness,"source_seq":source,"target":pin,"at_minute":now.0,
        "post_minutes":sent[1].minutes,"message_minutes":sent[0].minutes,"follow_minutes":follow[0].minutes,
        "follow_seq":followed,"scheduled_seq":last,"scheduled_minutes":scheduled[0].minutes,"follow_after_restart":true,
        "corrupt_save_rejected":true,"busy_and_real_refused":true,
        "future_before_after":[0,1],"private_before_after":[0,0],"unchanged_wallets":true,"process_hwm_kib":rss()})
    );
    Ok(())
}

pub fn run() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let seed: u64 = args.get(2).context("seed")?.parse()?;
    match (args[1].as_str(), args.len()) {
        ("bench", 3) => bench(seed),
        ("world", 5) => world(seed, Path::new(&args[3]), Path::new(&args[4]))?,
        _ => anyhow::bail!("index108 bench seed | world seed NEW_DIR STOCK_COPY.db"),
    }
    Ok(())
}
