use super::*;
use Command::*;
use Price::*;
use Principal::*;
use std::path::PathBuf;

struct Fresh(PathBuf);
impl Fresh {
    fn new() -> Result<(Self, Sim)> {
        use std::time::{SystemTime, UNIX_EPOCH};
        let dir = std::env::temp_dir().join(format!(
            "store86-{}-{}",
            std::process::id(),
            SystemTime::now().duration_since(UNIX_EPOCH)?.as_nanos()
        ));
        fs::create_dir(&dir)?;
        let db = dir.join("world.db");
        let s = create(&db, 86003)?;
        Ok((Self(db), s))
    }
}
impl Drop for Fresh {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(self.0.parent().unwrap());
    }
}
fn funded() -> Result<(Fresh, Sim)> {
    let (f, mut s) = Fresh::new()?;
    for id in 1..=6 {
        fixture(&mut s, id, Delta::Cash { amount: 5_000_000 })?;
    }
    Ok((f, s))
}
fn launch(s: &mut Sim, p: Price) -> Result<()> {
    list(s, OLD, offer(false, p))?;
    publish(s, OLD, Support)?;
    Ok(())
}
fn sign(s: &mut Sim, r: u32) -> Result<()> {
    resident(s, r, OLD, Install)?;
    resident(s, r, OLD, Register)?;
    Ok(())
}
fn reject(s: &mut Sim, actor: Principal, id: Id, c: Command) -> Result<()> {
    let before = (fingerprint(&s.world)?, s.world.market_seq);
    let req = request(&s.world, id, c);
    assert!(ON.validate(&s.world, actor, &req).is_err());
    let q = ON.send(s, actor, req)?;
    assert!(!q.accepted && q.event_ids.is_empty() && q.cost_minutes == 0 && q.amount_minor == 0);
    assert_eq!(before, (fingerprint(&s.world)?, s.world.market_seq));
    Ok(())
}
fn wallets(w: &World) -> [i64; 5] {
    [1, 2, 3, 4, 5].map(|id| w.residents[&id].cash_minor)
}

#[test]
fn off_is_inert_old_world_reopens() -> Result<()> {
    let (f, mut s) = Fresh::new()?;
    let q = request(&s.world, 1, Showcase);
    let before = s.store.load_events()?;
    assert!(!Session::default().send(&mut s, Publisher, q)?.accepted);
    let s = reliable(s, &f.0)?;
    assert_eq!(before, s.store.load_events()?);
    assert!(catalog(&s.world).is_empty());
    Ok(())
}

#[test]
fn seven_platforms_no_eighth_account_or_synthetic_install() -> Result<()> {
    let (f, mut s) = Fresh::new()?;
    for id in 1..=7 {
        publish(&mut s, id, Showcase)?;
    }
    let c = catalog(&s.world);
    assert_eq!(c.len(), 7);
    assert_eq!(
        (c[0].name.as_str(), c[4].name.as_str()),
        ("X (Twitter)", "YouTube")
    );
    assert!(
        c[4].capabilities.contains(&"short_video") && c[4].capabilities.contains(&"long_video")
    );
    assert_ne!(c[1].app_id, c[2].app_id);
    assert_eq!(c[1].capabilities, ["follow", "short_text", "thread"]);
    assert_ne!(c[5].app_id, c[6].app_id);
    assert!(
        c.iter()
            .all(|v| v.installed == 0 && v.registered == 0 && v.active_7d == 0)
    );
    reject(&mut s, Publisher, 8, Showcase)?;
    reject(&mut s, Publisher, 5, Showcase)?;
    reject(&mut s, Resident(3), 5, Install)?;
    assert_eq!(c, catalog(&reliable(s, &f.0)?.world));
    Ok(())
}

#[test]
fn no_unauthorized_calls_or_duplicate_work() -> Result<()> {
    let (_f, mut s) = funded()?;
    let o = offer(false, Free);
    for id in [0, MAX_ID + 1, OLD, 1] {
        reject(&mut s, Publisher, id, List(o.clone()))?;
    }
    work(&mut s, 1, 1, "Ровно", "app")?;
    reject(&mut s, Resident(1), OLD, List(o.clone()))?;
    for team in [
        vec![],
        vec![Share {
            owner: Owner::Resident(1),
            bps: 9999,
        }],
        vec![
            Share {
                owner: Owner::Resident(1),
                bps: 5000
            };
            2
        ],
        team(99999),
    ] {
        let mut bad = o.clone();
        bad.team = team;
        reject(&mut s, Publisher, OLD, List(bad))?;
    }
    for p in [
        Subscription { amount_minor: 0 },
        Subscription {
            amount_minor: i64::MAX,
        },
        Commission {
            amount_minor: 5,
            provider: 1,
            rate_bps: 1,
        },
    ] {
        reject(&mut s, Publisher, OLD, List(offer(false, p)))?;
    }
    publish(&mut s, OLD, List(o.clone()))?;
    reject(&mut s, Publisher, NEW, List(o))?;
    reject(&mut s, Resident(3), OLD, Support)?;
    reject(&mut s, Publisher, OLD, Install)?;
    for q in 0..3 {
        let mut req = request(&s.world, OLD, Support);
        match q {
            0 => req.world_id = "foreign".into(),
            1 => req.actor_account_id = Some(3),
            _ => req.expected_revision = 0,
        }
        assert!(!ON.send(&mut s, Publisher, req)?.accepted);
    }
    Ok(())
}

#[test]
fn interrupted_writer_retries_after_commit_without_duplicate() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Subscription { amount_minor: 1001 })?;
    sign(&mut s, 3)?;
    let mut stale = reopen(&f.0)?;
    let req = request(&s.world, OLD, Subscribe);
    let bal = wallets(&s.world);
    let res = ON.send(&mut s, Resident(3), req.clone())?;
    assert!(res.accepted);
    assert!(ON.send(&mut stale, Resident(3), req.clone()).is_err());
    drop(stale);
    let mut s = reliable(s, &f.0)?;
    assert_eq!(res, ON.send(&mut s, Resident(3), req.clone())?);
    assert!(!ON.send(&mut s, Resident(4), req.clone())?.accepted);
    let mut diff = req;
    diff.command = Visit;
    assert!(!ON.send(&mut s, Resident(3), diff)?.accepted);
    assert_eq!(wallets(&s.world)[2], bal[2] - 1001);
    reject(&mut s, Resident(3), OLD, Subscribe)?;
    reject(&mut s, Resident(3), OLD, Renew)?;
    Ok(())
}

#[test]
fn installation_is_not_use_or_consent_and_projection_does_not_spend() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Free)?;
    resident(&mut s, 3, OLD, Install)?;
    assert_eq!(catalog(&s.world)[0].installed, 1);
    reject(&mut s, Resident(3), OLD, Visit)?;
    resident(&mut s, 3, OLD, Decline)?;
    sign(&mut s, 4)?;
    assert_eq!(catalog(&s.world)[0].active_30d, 0);
    resident(&mut s, 4, OLD, Visit)?;
    resident(&mut s, 4, OLD, Rate { stars: 4 })?;
    reject(&mut s, Resident(4), OLD, Visit)?;
    let before = s.store.load_events()?;
    for _ in 0..12 {
        let cards = catalog(&s.world);
        assert_eq!(cards[0].active_7d, 1);
        assert_eq!(cards[0].stars_tenths, None);
        let wire = serde_json::to_string(&cards)?;
        for field in [
            "daily_limit_minor",
            "payer",
            "request_id",
            "cash_minor",
            "followers",
            "visits",
            "private_plan",
            "resident_id",
        ] {
            assert!(!wire.contains(field), "{field}");
        }
    }
    assert_eq!(before, s.store.load_events()?);
    assert_eq!(s.world.market.spent(4, 0), 12);
    let limit = s.world.market.private_plan(4, OLD).unwrap();
    assert_eq!(limit.reserve_minor, s.world.residents[&4].cash_minor / 10);
    let s = reliable(s, &f.0)?;
    assert_eq!(s.world.market.private_plan(4, OLD), Some(limit));
    Ok(())
}

#[test]
fn window_boundaries_churn_and_returns_are_distinct_people() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Free)?;
    for id in [3, 4] {
        sign(&mut s, id)?;
        resident(&mut s, id, OLD, Visit)?;
    }
    let t = s.world.now;
    s.run_until(t.plus_days(7))?;
    let c = &catalog(&s.world)[0];
    assert_eq!((c.active_7d, c.previous_7d, c.active_30d), (0, 2, 2));
    resident(&mut s, 3, OLD, Visit)?;
    resident(&mut s, 4, OLD, Uninstall)?;
    s.run_until(t.plus_days(30))?;
    let c = &catalog(&s.world)[0];
    assert_eq!(
        (
            c.active_30d,
            c.churn_30d,
            c.returned_7d,
            c.returned_30d,
            c.removed_30d
        ),
        (1, 1, 1, 0, 1)
    );
    assert_eq!(c.status, Status::Paused);
    publish(&mut s, OLD, Support)?;
    resident(&mut s, 3, OLD, Visit)?;
    assert_eq!(catalog(&reliable(s, &f.0)?.world)[0].returned_30d, 1);
    Ok(())
}

#[test]
fn odd_split_refund_original_owners_even_after_transfer_and_close() -> Result<()> {
    let (f, mut s) = funded()?;
    let mut o = offer(false, Subscription { amount_minor: 1001 });
    o.team = vec![
        Share {
            owner: Owner::Resident(2),
            bps: 3333,
        },
        Share {
            owner: Owner::Resident(1),
            bps: 6667,
        },
    ];
    list(&mut s, OLD, o)?;
    publish(&mut s, OLD, Support)?;
    let bal = wallets(&s.world);
    sign(&mut s, 3)?;
    let purchase = resident(&mut s, 3, OLD, Subscribe)?;
    let got = wallets(&s.world);
    assert_eq!(
        (got[0] - bal[0], got[1] - bal[1], got[2] - bal[2]),
        (667, 334, -1001)
    );
    publish(&mut s, OLD, Transfer { team: team(5) })?;
    publish(
        &mut s,
        OLD,
        SetStatus {
            status: Status::Closed,
        },
    )?;
    let mut s = reliable(s, &f.0)?;
    let reverse = Refund {
        payment: purchase.revision,
    };
    assert_eq!(publish(&mut s, OLD, reverse.clone())?.amount_minor, -1001);
    assert_eq!(wallets(&s.world), bal);
    reject(&mut s, Publisher, OLD, reverse)?;
    for action in [
        Support,
        SetStatus {
            status: Status::Live,
        },
        Transfer { team: team(2) },
    ] {
        reject(&mut s, Publisher, OLD, action)?;
    }
    for c in [Renew, Visit, Install, Subscribe] {
        reject(&mut s, Resident(3), OLD, c)?;
    }
    let c = &catalog(&s.world)[0];
    assert_eq!((c.founder, c.owner_id), (Some(1), Some(5)));
    Ok(())
}

#[test]
fn commission_one_till_not_sales_or_phantom_wages() -> Result<()> {
    let (f, mut s) = funded()?;
    fixture(
        &mut s,
        1,
        Delta::FoundBusiness {
            id: 1,
            name: "Бюро".into(),
            archetype: "other".into(),
            pitch: "Сервис".into(),
            fit: 0.5,
            capital_minor: 20_000_000,
            city: "kyiv".into(),
            district: "center".into(),
            target_staff: 2,
            wage_minor: 44_400,
        },
    )?;
    let mut o = offer(
        false,
        Commission {
            amount_minor: 1001,
            rate_bps: 1250,
            provider: 4,
        },
    );
    o.team = vec![Share {
        owner: Owner::Business(1),
        bps: 10_000,
    }];
    list(&mut s, OLD, o)?;
    publish(&mut s, OLD, Support)?;
    sign(&mut s, 3)?;
    let bal = wallets(&s.world);
    let till = s.world.businesses[&1].cash_minor;
    let month = |s: &Sim| {
        aiworld_core::business::month(
            &s.pack,
            &s.world,
            &s.world.businesses[&1],
            s.world.now,
            &mut aiworld_core::rng::Rng::keyed(86, &[1]),
        )
    };
    let a = month(&s);
    let pay = resident(&mut s, 3, OLD, Visit)?;
    let b = month(&s);
    assert_eq!(
        (a.revenue_minor, a.profit_minor, a.wages),
        (b.revenue_minor, b.profit_minor, b.wages)
    );
    assert_eq!(s.world.businesses[&1].sales_month, 0);
    assert_eq!(s.world.businesses[&1].cash_minor, till + 125);
    assert_eq!(wallets(&s.world)[2], bal[2] - 1001);
    assert_eq!(wallets(&s.world)[3], bal[3] + 876);
    let mut s = reliable(s, &f.0)?;
    publish(
        &mut s,
        OLD,
        Refund {
            payment: pay.revision,
        },
    )?;
    assert_eq!(wallets(&s.world), bal);
    assert_eq!(s.world.businesses[&1].cash_minor, till);
    Ok(())
}

#[test]
fn only_explicit_renewal_cancel_and_reprice() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Subscription { amount_minor: 503 })?;
    for id in [3, 4, 5] {
        sign(&mut s, id)?;
        resident(&mut s, id, OLD, Subscribe)?;
    }
    resident(&mut s, 3, OLD, Cancel)?;
    resident(&mut s, 3, OLD, Visit)?;
    let t = s.world.now;
    s.run_until(t.plus_days(30))?;
    publish(&mut s, OLD, Support)?;
    reject(&mut s, Resident(3), OLD, Renew)?;
    reject(&mut s, Resident(3), OLD, Visit)?;
    assert_eq!(resident(&mut s, 4, OLD, Renew)?.amount_minor, 503);
    let e = offer(false, Subscription { amount_minor: 1111 }).edition;
    publish(&mut s, OLD, Command::Release(e))?;
    reject(&mut s, Resident(5), OLD, Renew)?;
    resident(&mut s, 4, OLD, Visit)?;
    let s = reliable(s, &f.0)?;
    assert_eq!(catalog(&s.world)[0].version, 2);
    Ok(())
}

#[test]
fn no_negative_wallet_no_overflow_no_partial_debit() -> Result<()> {
    let (_f, mut s) = funded()?;
    launch(&mut s, Subscription { amount_minor: 333 })?;
    sign(&mut s, 3)?;
    let cash = s.world.residents[&3].cash_minor;
    fixture(&mut s, 3, Delta::Cash { amount: 332 - cash })?;
    reject(&mut s, Resident(3), OLD, Subscribe)?;
    fixture(&mut s, 3, Delta::Cash { amount: 1 })?;
    let credit = i64::MAX - s.world.residents[&1].cash_minor;
    fixture(&mut s, 1, Delta::Cash { amount: credit })?;
    reject(&mut s, Resident(3), OLD, Subscribe)?;
    fixture(&mut s, 1, Delta::Cash { amount: -credit })?;
    let pay = resident(&mut s, 3, OLD, Subscribe)?;
    assert_eq!(s.world.residents[&3].cash_minor, 0);
    let old = s.world.residents[&1].cash_minor;
    fixture(&mut s, 1, Delta::Cash { amount: -old })?;
    reject(
        &mut s,
        Publisher,
        OLD,
        Refund {
            payment: pay.revision,
        },
    )?;
    assert_eq!(s.world.residents[&3].cash_minor, 0);
    Ok(())
}

#[test]
fn old_app_keeps_income_only_for_unbound_source() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Free)?;
    work(&mut s, 1, 2, "Ровно", "app")?;
    work(&mut s, 2, 1, "Ровно", "app")?;
    publish(
        &mut s,
        OLD,
        SetStatus {
            status: Status::Closed,
        },
    )?;
    s.run_until(s.world.now.plus_days(65))?;
    let s = reliable(s, &f.0)?;
    assert_eq!(s.world.residents[&1].works[0].income_minor, 0);
    assert!(s.world.residents[&1].works[1].income_minor > 0);
    assert!(s.world.residents[&2].works[0].income_minor > 0);
    Ok(())
}

#[test]
fn forged_receipt_or_legacy_event_breaks_saved_replay() -> Result<()> {
    for n in 0..4 {
        let (f, mut s) = funded()?;
        launch(&mut s, Subscription { amount_minor: 109 })?;
        sign(&mut s, 3)?;
        let mut e = ON.validate(&s.world, Resident(3), &request(&s.world, OLD, Subscribe))?;
        match n {
            0 => e.postings[0].amount_minor += 1,
            1 => e.at_minute += 1,
            2 => e.request.expected_revision += 1,
            _ => {}
        }
        let event = if n < 3 {
            Event::AppMarket { entry: Box::new(e) }
        } else {
            Event::WorkMonthly {
                id: 1,
                work: 1,
                income_minor: 200,
                finished_quality: None,
            }
        };
        s.store.append(s.world.now, &event)?;
        drop(s);
        assert!(reopen(&f.0).is_err());
        assert!(Sim::open(&f.0, pack()?, brain()).is_err());
    }
    Ok(())
}

#[test]
fn public_feed_skips_private_receipts_but_cursor_advances() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Subscription { amount_minor: 955 })?;
    let seq = s.world.market_seq;
    sign(&mut s, 3)?;
    resident(&mut s, 3, OLD, Subscribe)?;
    let (events, last) = events_db::events_after(&f.0, seq, 20).unwrap();
    assert!(events.is_empty());
    assert_eq!(last, s.world.market_seq);
    assert_eq!(events_db::last_seq(&f.0).unwrap(), last);
    Ok(())
}

#[test]
fn declined_trial_not_nagged_in_same_version() -> Result<()> {
    let (_f, mut s) = funded()?;
    launch(&mut s, Free)?;
    for i in 1..=8 {
        resident(&mut s, i, OLD, Install)?;
        resident(&mut s, i, OLD, Decline)?;
        assert!(
            choose(&s.world, i, Policy::Economy)
                .unwrap()
                .actions
                .is_empty()
        );
    }
    Ok(())
}

#[test]
fn price_outside_budget_can_leave_everyone_out() -> Result<()> {
    let (_f, mut s) = funded()?;
    launch(
        &mut s,
        Subscription {
            amount_minor: 100_000_000,
        },
    )?;
    for policy in [Policy::Economy, Policy::Fit] {
        for r in 1..=32 {
            assert!(choose(&s.world, r, policy).is_none_or(|d| d.actions.is_empty()));
        }
    }
    let c = &catalog(&s.world)[0];
    assert_eq!(
        (c.active_7d, c.active_30d, c.installed, c.registered),
        (0, 0, 0, 0)
    );
    Ok(())
}

#[test]
fn shared_time_is_bounded_even_for_free_apps() -> Result<()> {
    let (f, mut s) = funded()?;
    let mut o = offer(false, Free);
    o.edition.minutes = 18;
    list(&mut s, OLD, o)?;
    list(&mut s, NEW, offer(true, Free))?;
    for id in [OLD, NEW] {
        publish(&mut s, id, Support)?;
        reject(&mut s, Publisher, id, Support)?;
    }
    sign(&mut s, 3)?;
    resident(&mut s, 3, OLD, Visit)?;
    let mut s = reliable(s, &f.0)?;
    assert_eq!(s.world.market.spent(3, s.world.now.0), 23);
    reject(&mut s, Resident(3), NEW, Install)?;
    s.run_until(s.world.now.plus_days(1))?;
    resident(&mut s, 3, NEW, Install)?;
    assert_eq!(s.world.market.spent(3, s.world.now.0), 2);
    Ok(())
}

#[test]
fn real_work_from_judge_cannot_be_sold_before_release() -> Result<()> {
    let (f, mut s) = funded()?;
    let o = offer(false, Free);
    let resolved = s.act_now(
        1,
        "планировщик",
        vec![Primitive::CreateWork {
            work: "app".into(),
            title: o.name.clone(),
        }],
        s.world.now,
    )?;
    assert!(resolved[0].ok);
    assert_eq!(resolved[0].minutes, 240);
    reject(&mut s, Publisher, OLD, List(o.clone()))?;
    let start = s.world.now;
    s.run_until(start.plus_days(190))?;
    assert!(s.world.residents[&1].works[0].published.is_some());
    publish(&mut s, OLD, List(o))?;
    publish(&mut s, OLD, Support)?;
    sign(&mut s, 3)?;
    resident(&mut s, 3, OLD, Visit)?;
    s.run_until(start.plus_days(220))?;
    let s = reliable(s, &f.0)?;
    assert_eq!(s.world.residents[&1].works[0].income_minor, 0);
    assert!(s.world.market.private_plan(3, OLD).is_some());
    Ok(())
}

#[test]
fn positive_review_by_actual_contact_breaks_tie_but_external_reach_does_not() -> Result<()> {
    let (f, mut s) = funded()?;
    launch(&mut s, Free)?;
    let mut other = offer(true, Free);
    other.edition = offer(false, Free).edition;
    list(&mut s, NEW, other)?;
    publish(&mut s, NEW, Support)?;
    let pick = |s: &Sim, rid, policy| {
        choose(&s.world, rid, policy)?
            .actions
            .into_iter()
            .find_map(|(id, cmd)| matches!(cmd, Visit).then_some(id))
    };
    let mut target = None;
    for id in 5..=32 {
        if choose(&s.world, id, Policy::Fit).is_none() {
            continue;
        }
        for app in [OLD, NEW] {
            resident(&mut s, id, app, Install)?;
            resident(&mut s, id, app, Register)?;
        }
        if let Some(choice) = pick(&s, id, Policy::Fit) {
            target = Some((id, choice));
            break;
        }
    }
    let (id, base) = target.expect("eligible decision");
    let alt = if base == OLD { NEW } else { OLD };
    let a = pick(&s, id, Policy::Economy);
    fixture(&mut s, id, Delta::Relation { with: 3, d: 1.0 })?;
    fixture(
        &mut s,
        3,
        Delta::Post {
            id: 1,
            text: "Город".into(),
            topic: "Киев".into(),
            likes: 300,
            comments: 10,
            new_followers: 999_999,
        },
    )?;
    assert_eq!(pick(&s, id, Policy::Fit), Some(base));
    assert!(catalog(&s.world).iter().all(|c| c.active_7d == 0));
    for cmd in [Install, Register, Visit] {
        resident(&mut s, 3, alt, cmd)?;
    }
    assert_eq!(pick(&s, id, Policy::Fit), Some(base));
    resident(&mut s, 3, alt, Rate { stars: 5 })?;
    let mut s = reliable(s, &f.0)?;
    assert_eq!(pick(&s, id, Policy::Economy), a);
    assert_eq!(pick(&s, id, Policy::Fit), Some(alt));
    resident(&mut s, 3, alt, Rate { stars: 2 })?;
    assert_eq!(pick(&s, id, Policy::Fit), Some(base));
    Ok(())
}

#[test]
fn steady_defers_automatic_cleanup_but_not_manual_exit() -> Result<()> {
    let (_f, mut s) = funded()?;
    launch(&mut s, Subscription { amount_minor: 97 })?;
    for id in [3, 4] {
        sign(&mut s, id)?;
        resident(&mut s, id, OLD, Subscribe)?;
        resident(&mut s, id, OLD, Visit)?;
    }
    let start = s.world.now;
    let mut w = s.world.clone();
    w.now = start.plus_days(28);
    // Force an outside option without changing the accounting or private choice policy.
    w.residents.get_mut(&3).unwrap().body.energy = 0.;
    let cleanup = |w: &World, mode| {
        choose(w, 3, mode)
            .unwrap()
            .actions
            .contains(&(OLD, Uninstall))
    };
    assert!(cleanup(&w, Policy::Fit));
    assert!(!cleanup(&w, Policy::Steady));
    w.now = start.plus_days(30);
    assert!(cleanup(&w, Policy::Steady));
    resident(&mut s, 4, OLD, Uninstall)?;
    assert_eq!(catalog(&s.world)[0].installed, 1);
    reject(&mut s, Resident(4), OLD, Renew)?;
    Ok(())
}
