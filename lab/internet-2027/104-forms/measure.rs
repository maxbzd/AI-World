//! Run this test separately with --nocapture --test-threads=1.
use super::*;

fn rss_kib() -> Option<u64> {
    std::fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find(|s| s.starts_with("VmRSS:"))?
        .split_whitespace()
        .nth(1)?
        .parse()
        .ok()
}

#[test]
fn assigned_pairs() {
    let (db, base, [owner, a, b]) = setup();
    let mut baseline = None;
    let mut changed = None;
    let mut native = None;
    for mode in ["control", "forms", "forms", "control"] {
        let file = db.0.join(format!("{}.db", next()));
        base.fork(&file, None).unwrap();
        let mut sim = Sim::open_saved(&file, pack(), brain()).unwrap();
        let before = sim.world.digest();
        let balances = |s: &Sim| {
            s.world
                .residents
                .values()
                .map(|r| (r.id, r.cash_minor))
                .collect::<Vec<_>>()
        };
        let before_cash = balances(&sim);
        let mut seqs = vec![];
        let mut submit_us = None;
        if mode == "forms" {
            let start = std::time::Instant::now();
            let mut deterministic = |s: &mut Sim, actor, intent, why| {
                let mut c = cmd(s, actor, intent);
                c.request_id = format!("m:{actor}:{}", c.expected_revision);
                let out = run(s, c.clone(), why);
                seqs.extend(out.event_refs);
                c
            };
            deterministic(
                &mut sim,
                owner,
                Intent::Publish {
                    previous: None,
                    terms: booking(2800, 12345),
                },
                Reason::Applied,
            );
            let initial = desk(&sim, None).pages[0].page.target.clone();
            let stale = cmd(&sim, a, ticket(&initial, 12345));
            deterministic(
                &mut sim,
                owner,
                Intent::Publish {
                    previous: Some(initial),
                    terms: booking(2800, 12346),
                },
                Reason::Applied,
            );
            run(&mut sim, stale, Reason::Stale);
            let target = desk(&sim, None).pages[0].page.target.clone();
            let c = deterministic(&mut sim, a, ticket(&target, 12346), Reason::Applied);
            deterministic(&mut sim, b, ticket(&target, 12346), Reason::Busy);
            submit_us = Some(start.elapsed().as_micros() as u64);
            drop(sim);
            sim = Sim::open_saved(&file, pack(), brain()).unwrap();
            assert_eq!(run(&mut sim, c, Reason::Replayed).event_refs, vec![seqs[2]]);
            let saved = desk(&sim, Some(a)).entries;
            assert_eq!((saved.len(), saved[0].total_minor), (1, 12346));
            assert!(desk(&sim, Some(b)).entries.is_empty());
            assert_eq!(desk(&sim, Some(owner)).entries.len(), 1);
        }
        assert_eq!(sim.world.now.0, 0);
        assert_eq!(before_cash, balances(&sim));
        let start = std::time::Instant::now();
        let stats = sim.run_until(SimTime(14 * 1440)).unwrap();
        let turn_us = start.elapsed().as_micros();
        let rss = rss_kib();
        let digest = sim.world.digest();
        let cash = balances(&sim);
        let events = sim.store.load_events().unwrap();
        let payload_bytes = events
            .iter()
            .filter_map(|(_, e)| {
                matches!(e, aiworld_core::events::Event::SiteForm { .. })
                    .then(|| serde_json::to_vec(e).unwrap().len())
            })
            .sum::<usize>();
        let existing = events
            .iter()
            .filter(|(_, e)| !matches!(e, aiworld_core::events::Event::SiteForm { .. }))
            .cloned()
            .collect::<Vec<_>>();
        if let Some(ref rows) = native {
            assert_eq!(&existing, rows);
        } else {
            native = Some(existing);
        }
        let check = if mode == "forms" {
            &mut changed
        } else {
            &mut baseline
        };
        if let Some((d, rows)) = check {
            assert_eq!(*d, digest);
            assert_eq!(rows, &events);
        } else {
            *check = Some((digest, events));
        }
        drop(sim);
        let after = Sim::open_saved(&file, pack(), brain()).unwrap();
        assert_eq!(after.world.digest(), digest);
        assert_eq!(cash, balances(&after));
        println!(
            "TRACE {}",
            serde_json::json!({"seed":seed(),"world_id":WORLD,"mode":mode,"ids":[owner,a,b],
            "seqs":seqs,"before":format!("{before:016x}"),"after":format!("{digest:016x}"),"events":stats.events,
            "now":after.world.now.0,"cash_before":before_cash.iter().map(|x|x.1).sum::<i64>(),
            "cash_after":cash.iter().map(|x|x.1).sum::<i64>(),"charged":0,"minutes_spent":0,
            "minutes_reserved":if mode=="forms"{45}else{0},"payload_bytes":payload_bytes,
            "flow_us_with_assertions":submit_us,"rss_kib_after_turn":rss,"turn_us":turn_us})
        );
    }
    assert_ne!(baseline.unwrap().0, changed.unwrap().0);
}
