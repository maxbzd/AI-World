// Included only in the #[cfg(test)] history module. Real, disposable R6 files.
use std::process::Command as Child;
use std::time::Instant;

fn route() -> [(u64, &'static str, Payload); 8] {
    [
        (1, "install:x", install()),
        (1, "grant:x", grant()),
        (1, "open:x", open()),
        (5, "install:y", install()),
        (5, "grant:y", grant()),
        (5, "open:y", open()),
        (1, "post", publish()),
        (5, "gift", transfer()),
    ]
}

fn journal(path: &Path) -> Vec<u8> {
    let db = Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    let mut q = db
        .prepare("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")
        .unwrap();
    let rows = q
        .query_map([], |r| {
            Ok((
                r.get::<_, i64>(0)?,
                r.get::<_, i64>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, Option<u32>>(3)?,
                r.get::<_, String>(4)?,
            ))
        })
        .unwrap();
    let mut bytes = Vec::new();
    for row in rows {
        serde_json::to_writer(&mut bytes, &row.unwrap()).unwrap();
        bytes.push(b'\n');
    }
    bytes
}

fn projection(s: &Sim) -> Vec<u8> {
    let w = &s.world;
    let people = w
        .residents
        .iter()
        .map(|(id, r)| {
            (
                *id,
                r.cash_minor,
                r.deposit_minor,
                r.wake_at,
                &r.relations,
                &r.life,
            )
        })
        .collect::<Vec<_>>();
    serde_json::to_vec(&(
        s.digital_snapshot(WORLD),
        &w.digital,
        &w.agendas,
        &w.paths,
        &w.posts,
        people,
        w.digest(),
    ))
    .unwrap()
}

struct Trial {
    journal: Vec<u8>,
    state: Vec<u8>,
    links: Vec<Evidence>,
    metrics: serde_json::Value,
}
impl Trial {
    fn compare(&self, other: &Self) {
        assert!(self.journal == other.journal, "journal differs");
        assert!(
            self.state == other.state,
            "calendar, people or wallets differ"
        );
        assert_eq!(self.links, other.links);
    }
}

fn interrupt(stage: usize, side: &str, save: &Save) {
    let result = Child::new(std::env::current_exe().unwrap())
        .args([
            "--exact",
            "history::digital::tests::real_recovery",
            "--test-threads=1",
        ])
        .current_dir(&save.0)
        .env("HISTORY93_INTERRUPT", format!("{stage}:{side}"))
        .output()
        .unwrap();
    assert_eq!(
        result.status.code(),
        Some(if side == "before" { 93 } else { 94 }),
        "child failed: {} {}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr)
    );
}

fn crash_child(case: String) -> ! {
    let cwd = std::env::current_dir().unwrap();
    assert!(
        cwd.file_name()
            .unwrap()
            .to_string_lossy()
            .starts_with("history93-")
    );
    let (stage, side) = case.split_once(':').unwrap();
    let mut s = Sim::open_saved(&cwd.join("world.db"), pack(), brain()).unwrap();
    let (app, key, payload) = route()[stage.parse::<usize>().unwrap()].clone();
    let c = command(&s, app, key, payload);
    let _ = s.confirm_at(&host(app), c, |b| match (side, b) {
        ("before", commit::Boundary::BeforeCommit) => std::process::exit(93),
        ("after", commit::Boundary::AfterCommit) => std::process::exit(94),
        _ => {}
    });
    panic!("missed interruption")
}

fn trial(source: &Save, mode: &str) -> Trial {
    let db = Save::new();
    std::fs::copy(source.db(), db.db()).unwrap(); // source is already closed
    let original = journal(&db.db());
    let mut s = db.open();
    assert!(s.world.digital.is_empty());
    assert!(original == journal(&db.db()), "opening invented events");
    let initial = s.world.now;
    let start_rev = s.world.journal_revision;
    let mut commands = vec![];
    let mut links = vec![];
    let mut confirms_us = 0;
    let mut before = None;
    let mut after = None;
    let mut denied = 0;
    let mut prelude_us = 0;
    if mode != "off" {
        let started = Instant::now();
        advance(&mut s, 19 * 60);
        prelude_us += started.elapsed().as_micros();
        for (stage, (app, key, payload)) in route().into_iter().enumerate() {
            if matches!(stage, 5 | 6 | 7) {
                if stage == 5 {
                    let busy = command(&s, app, "collision", open());
                    reject(&mut s, &busy, Reason::Busy);
                    denied += 1;
                }
                let last: &Evidence = links.last().unwrap();
                let started = Instant::now();
                advance(&mut s, last.result.cost_minutes.max(1));
                prelude_us += started.elapsed().as_micros();
            }
            if stage == 1 {
                let denied_open = command(&s, 1, "no-grant", open());
                reject(&mut s, &denied_open, Reason::PermissionDenied);
                denied += 1;
            }
            if stage == 7 {
                before = Some((
                    s.world.residents[&1].cash_minor,
                    s.world.residents[&2].cash_minor,
                ));
            }
            let c = command(&s, app, key, payload);
            let prev = s.world.journal_revision;
            let before_digest = s.world.digest();
            if mode == "before" || mode == "after" {
                drop(s);
                interrupt(stage, mode, &db);
                s = db.open();
                assert_eq!(s.world.journal_revision, prev + i64::from(mode == "after"));
                if mode == "before" {
                    assert_eq!(s.world.digest(), before_digest);
                }
            }
            let clock = Instant::now();
            let reply = send(&mut s, &c);
            confirms_us += clock.elapsed().as_micros();
            assert!(reply.accepted, "{key} {reply:?}");
            assert_eq!(reply.revision, prev + 1);
            assert_eq!(s.world.journal_revision, prev + 1);
            if mode != "A" {
                assert_eq!(send(&mut s, &c), reply);
                let mut changed = c.clone();
                changed.payload = if stage == 7 {
                    Payload::Action {
                        action: Action::Transfer {
                            to: 2,
                            amount_minor: 12346,
                        },
                    }
                } else {
                    Payload::Permission { allowed: false }
                };
                reject(&mut s, &changed, Reason::Conflict);
                denied += 1;
            }
            let proof = s.digital_evidence(WORLD, 1, key).unwrap().unwrap();
            assert_eq!(proof.result, reply);
            assert_eq!(
                (
                    proof.seq,
                    proof.actor,
                    proof.kind,
                    proof.at_minute,
                    proof.payload_version
                ),
                (prev + 1, 1, c.kind, c.expected_minute, 1)
            );
            assert_eq!(proof.target, c.target);
            let sources: Vec<i64> = match stage {
                0 | 3 => vec![],
                1 => vec![links[0].seq],
                4 => vec![links[3].seq],
                2 | 6 => vec![links[0].seq, links[1].seq],
                _ => vec![links[3].seq, links[4].seq],
            };
            assert_eq!(proof.source_refs, sources);
            if let Some(id) = reply.post_id {
                assert!(
                    s.world
                        .posts
                        .iter()
                        .any(|p| p.id == id && p.author == 1 && p.at.0 == proof.at_minute)
                );
            }
            commands.push(c);
            links.push(proof);
        }
        assert!(links[6].result.post_id.is_some());
        let (payer, payee) = before.unwrap();
        after = Some((
            s.world.residents[&1].cash_minor,
            s.world.residents[&2].cash_minor,
        ));
        assert_eq!(after.unwrap(), (payer - 12345, payee + 12345));
        assert_eq!(links[7].result.amount_minor, 12345);
    }
    let t = Instant::now();
    s.run_until(initial.plus_days(30)).unwrap();
    let turn_us = prelude_us + t.elapsed().as_micros();
    let prior = projection(&s);
    drop(s);
    let t = Instant::now();
    let mut s = db.open();
    let reopen_us = t.elapsed().as_micros();
    assert!(prior == projection(&s), "restored projection changed");
    let bytes = journal(&db.db());
    assert!(bytes.starts_with(&original), "legacy prefix changed");
    for (c, link) in commands.iter().zip(&links) {
        assert_eq!(
            s.digital_evidence(WORLD, 1, &c.request_id)
                .unwrap()
                .as_ref(),
            Some(link)
        );
        let mut h = host(c.target.id);
        h.version = 2;
        h.allowed = false;
        h.free_minutes = 0;
        assert_eq!(s.confirm_digital(&h, c.clone()).unwrap(), link.result);
    }
    assert!(
        prior == projection(&s) && bytes == journal(&db.db()),
        "retry at day 30 changed history"
    );
    let w = &s.world;
    let me = &w.residents[&1];
    let metrics = serde_json::json!({
        "mode":mode,"seed":w.seed,"start":initial.0,"now":w.now.0,"initial_seq":start_rev,
        "seq":w.journal_revision,"digest":format!("{:016x}",w.digest()),"journal_bytes":bytes.len(),
        "journal_fnv":format!("{:016x}",crate::rng::fnv1a(&bytes)),
        "cash_before":before,"cash_after":after,"cash_final":[me.cash_minor,w.residents[&2].cash_minor],
        "messages":w.residents.values().map(|r|r.life.messages_sent).sum::<u32>(),
        "relationships":w.residents.values().map(|r|r.relations.len()).sum::<usize>(),
        "actor_posts":me.life.posts,"minutes":links.iter().map(|r|r.result.cost_minutes).sum::<i64>(),
        "denied":denied,"confirms_us":confirms_us,"turn_us":turn_us,"reopen_us":reopen_us,
    });
    Trial {
        journal: bytes,
        state: prior,
        links,
        metrics,
    }
}

fn unchanged_legacy(seed: u64, age: &str) -> Save {
    let source = Save::new();
    if age == "fresh" {
        drop(source.create(seed));
    } else if let Some(tool) = std::env::var_os("HISTORY93_LEGACY") {
        let out = Child::new(tool)
            .current_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join(".."))
            .arg(source.db())
            .arg(seed.to_string())
            .arg(age)
            .output()
            .unwrap();
        assert!(
            out.status.success(),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
    } else {
        let mut s = source.create(seed);
        if age == "old" {
            let t = s.world.now.plus_days(7);
            s.run_until(t).unwrap();
        }
    }
    source
}

#[test]
fn real_recovery() {
    if let Ok(case) = std::env::var("HISTORY93_INTERRUPT") {
        crash_child(case);
    }
    let seed = std::env::var("HISTORY93_SEED")
        .unwrap_or("93001".to_owned())
        .parse()
        .unwrap();
    let age = std::env::var("HISTORY93_AGE").unwrap_or("old".to_owned());
    assert!(matches!(age.as_str(), "fresh" | "old"));
    let source = unchanged_legacy(seed, &age);
    let off = trial(&source, "off");
    if std::env::var_os("HISTORY93_LEGACY").is_some() {
        let base = unchanged_legacy(seed, if age == "old" { "off" } else { "fresh_off" });
        assert!(off.journal == journal(&base.db()), "OFF changed R6 journal");
        assert!(
            off.state == projection(&base.open()),
            "OFF changed R6 projection"
        );
    }
    let a = trial(&source, "A");
    let aa = trial(&source, "AA");
    let before = trial(&source, "before");
    let after = trial(&source, "after");
    for b in [&aa, &before, &after] {
        a.compare(b);
    }
    assert!(off.journal != a.journal && off.state != a.state);
    println!(
        "HISTORY93 {}",
        serde_json::json!({"age":age,"control":off.metrics,"first":a.metrics,"repeat":aa.metrics,"before":before.metrics,"after":after.metrics,"links":a.links})
    );
}
