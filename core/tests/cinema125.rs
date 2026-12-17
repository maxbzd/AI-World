include!("../../lab/internet-2027/125-cinema/fixture.rs");

#[test]
fn one_ticket_real_wallet_resume_and_receipt_replay() {
    let (p, a, b, v) = fixture(125101);
    let mut author = p.open(a);
    let first = publish(&mut author, a, 1);
    let w = window(&author);
    let second = send(
        &mut author,
        a,
        Action::License {
            title_id: first.title_id,
            service: Service::Netflix,
            previous: None,
            window: Some(w),
        },
    )
    .link;
    let same_name = publish(&mut p.open(b), b, 1);
    assert_ne!(first.title_id, same_name.title_id);
    let mut s = p.open(v);
    let fragment = send(&mut s, v, start(first, 15));
    deny(
        &mut s,
        v,
        Action::Confirm {
            start_seq: fragment.seq,
        },
    );
    assert_eq!(fragment.cost_minutes, 15);
    p.tick(15);
    let mut s = p.open(v);
    let paused = send(
        &mut s,
        v,
        Action::Confirm {
            start_seq: fragment.seq,
        },
    );
    assert_eq!(
        (paused.amount_minor, paused.position, paused.completed),
        (0, 15, false)
    );
    deny(
        &mut s,
        v,
        Action::Review {
            link: first,
            stars: 5,
            text: "ролик".into(),
        },
    );
    deny(&mut s, v, start(first, 15));
    let mine = s.desk().unwrap();
    assert_eq!(
        mine.catalog
            .cards
            .iter()
            .find(|c| c.link == same_name)
            .unwrap()
            .position,
        Some(0)
    );
    assert_eq!(
        mine.catalog
            .cards
            .iter()
            .find(|c| c.link == second)
            .unwrap()
            .position,
        Some(15)
    );
    // Do not replace an occupied R6 slot. Find the next eligible day.
    let mut found = None;
    for _ in 0..10 {
        p.tick(1440);
        let mut s = p.open(v);
        if let Ok(accepted) = s.submit(req(&s, v, start(second, 15))) {
            found = Some(accepted.receipt.seq);
            break;
        }
    }
    let seq = found.unwrap();
    p.tick(15);
    let before = p.sim().world;
    let mut s = p.open(v);
    let q = req(&s, v, Action::Confirm { start_seq: seq });
    let done = s.submit(q.clone()).unwrap();
    assert_eq!(
        (
            done.receipt.amount_minor,
            done.receipt.position,
            done.receipt.completed
        ),
        (123, 30, true)
    );
    assert!(p.open(v).submit(q.clone()).unwrap().replayed);
    let mut fake = q;
    fake.action = Action::Cancel { start_seq: seq };
    assert!(s.submit(fake).is_err());
    let after = p.sim().world;
    assert_eq!(
        after.residents[&a].cash_minor,
        before.residents[&a].cash_minor + 123
    );
    assert_eq!(
        after.residents[&v].cash_minor,
        before.residents[&v].cash_minor - 123
    );
    assert_eq!(after.residents[&a].works[0].income_minor, 123);
    assert_eq!(after.residents[&b].works[0].income_minor, 0);
    deny(&mut s, v, start(first, 1));
    deny(&mut s, v, Action::Confirm { start_seq: seq });
    send(
        &mut s,
        v,
        Action::Review {
            link: second,
            stars: 4,
            text: "хорошо".into(),
        },
    );
    send(
        &mut s,
        v,
        Action::Review {
            link: second,
            stars: 5,
            text: "пересмотрел оценку".into(),
        },
    );
    assert_eq!(
        s.catalog()
            .unwrap()
            .cards
            .iter()
            .find(|x| x.link == second)
            .unwrap()
            .reviews,
        vec![(5, "пересмотрел оценку".into())]
    );
    send(
        &mut s,
        v,
        Action::RemoveReview {
            title_id: first.title_id,
        },
    );
    assert!(
        s.catalog()
            .unwrap()
            .cards
            .iter()
            .all(|x| x.reviews.is_empty())
    );
    let mut sim = p.sim();
    let t = sim.world.now.next_monthly(1, 0);
    sim.run_until(t).unwrap();
    assert_eq!(sim.world.residents[&a].works[0].income_minor, 123);
    assert!(sim.world.residents[&a].works[1].income_minor > 0);
    assert_eq!(p.sim().world.digest(), sim.world.digest());
    // A manually duplicated estimate on the same work and month must not
    // turn into additional author revenue in either loading path.
    let duplicate = Event::WorkMonthly {
        id: a,
        work: 1,
        income_minor: 123,
        finished_quality: None,
    };
    sim.store.append(t, &duplicate).unwrap();
    drop(sim);
    for result in [
        Sim::open_saved(&p.0, pack(), mind()),
        Sim::open(&p.0, pack(), mind()),
    ] {
        let err = result.err().expect("duplicate monthly takings");
        assert!(format!("{err:#}").contains("duplicate monthly income"));
    }
}

#[test]
fn a_license_is_not_the_original_and_cannot_outlive_a_move() {
    let (p, a, b, v) = fixture(125102);
    let mut s = p.open(a);
    let mut w = window(&s);
    let l = publish(&mut s, a, 1);
    let seq = send(&mut p.open(v), v, start(l, 10)).seq;
    let mut s = p.open(a);
    w.premiere = s.now().plus_days(7);
    let action = Action::License {
        title_id: l.title_id,
        service: l.service,
        previous: Some(l.license_seq),
        window: Some(w.clone()),
    };
    deny(&mut p.open(b), b, action.clone());
    let later = send(&mut s, a, action.clone()).link;
    deny(&mut s, a, action);
    assert!(!s.catalog().unwrap().cards[0].available);
    p.tick(10);
    let mut player = p.open(v);
    deny(&mut player, v, Action::Confirm { start_seq: seq });
    send(&mut player, v, Action::Cancel { start_seq: seq });
    deny(&mut player, v, start(l, 10));
    deny(&mut player, v, start(later, 10));
    assert_eq!(player.desk().unwrap().catalog.cards[0].position, Some(0));
    let next = send(
        &mut p.open(a),
        a,
        Action::License {
            title_id: l.title_id,
            service: l.service,
            previous: Some(later.license_seq),
            window: None,
        },
    )
    .link;
    assert!(p.open(v).catalog().unwrap().cards.is_empty());
    w.premiere = p.sim().world.now;
    w.until = w.premiere.plus_minutes(30);
    let mut s = p.open(a);
    let current = send(
        &mut s,
        a,
        Action::License {
            title_id: l.title_id,
            service: l.service,
            previous: Some(next.license_seq),
            window: Some(w),
        },
    )
    .link;
    deny(&mut p.open(b), b, start(current, 30)); // ends at exclusive cutoff
    p.tick(30);
    assert!(p.open(b).catalog().unwrap().cards.is_empty());
    deny(&mut p.open(b), b, start(current, 5));
}
#[test]
fn false_premiere_missing_or_already_enrolled_and_chapter_collision() {
    let (p, a, b, _) = fixture(125103);
    let mut s = p.open(a);
    let win = window(&s);
    let release = |work_id, series_id, season, episode| Action::Release {
        work_id,
        minutes: 45,
        chapter: Some(Chapter {
            series_id,
            season,
            episode,
            series_title: "Линия".into(),
        }),
        service: Service::Independent,
        window: win.clone(),
    };
    deny(&mut s, a, release(99, None, 1, 1));
    deny(&mut s, a, release(1, None, 2, 1));
    let first = send(&mut s, a, release(1, None, 1, 1)).link;
    deny(&mut s, a, release(1, None, 1, 1));
    deny(&mut s, a, release(2, Some(first.title_id), 1, 1));
    deny(&mut p.open(b), b, release(1, Some(first.title_id), 2, 1));
    send(&mut s, a, release(2, Some(first.title_id), 2, 1));
    let episodes = s.catalog().unwrap().cards;
    assert_eq!(episodes.len(), 2);
    assert_eq!(episodes[1].chapter.as_ref().unwrap().season, 2);
    assert_eq!(
        episodes[0].chapter.as_ref().unwrap().series_id,
        Some(first.title_id)
    );
}

#[test]
fn wrong_principal_fork_observer_and_revoked_views() {
    let (p, a, b, v) = fixture(125104);
    assert!(Session::open(&p.0, pack(), Access::Disabled).is_err());
    let link = publish(&mut p.open(a), a, 1);
    let mut anonymous = Session::open(&p.0, pack(), Access::Observer).unwrap();
    let player = p.open(v);
    let q = req(&player, v, start(link, 5));
    assert!(anonymous.desk().is_err());
    assert!(
        !serde_json::to_string(&anonymous.catalog().unwrap())
            .unwrap()
            .contains("position")
    );
    assert!(anonymous.submit(q.clone()).is_err());
    assert!(p.open(b).submit(q.clone()).is_err());
    let duplicate = Copy::path(125190);
    p.sim().fork(&duplicate.0, None).unwrap();
    assert!(duplicate.open(v).submit(q.clone()).is_err());
    send(
        &mut p.open(a),
        a,
        Action::License {
            title_id: link.title_id,
            service: link.service,
            previous: Some(link.license_seq),
            window: None,
        },
    );
    assert!(player.catalog().is_err());
    assert!(player.desk().is_err());
    assert!(p.open(v).submit(q).is_err());
}
#[test]
fn aborted_insert_is_not_an_accepted_watch() {
    let (p, a, _, v) = fixture(125105);
    let link = publish(&mut p.open(a), a, 1);
    let db = p.sql();
    db.execute_batch("CREATE TRIGGER interrupt BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'disk failure'); END;").unwrap();
    let mut s = p.open(v);
    let before = s.revision();
    let q = req(&s, v, start(link, 5));
    assert!(s.submit(q.clone()).is_err());
    assert_eq!(s.revision(), before);
    assert!(p.open(v).desk().unwrap().pending.is_none());
    db.execute_batch("DROP TRIGGER interrupt;").unwrap();
    assert_eq!(p.open(v).submit(q).unwrap().receipt.seq, before + 1);
}
#[test]
fn corrupt_amount_sequence_and_header_do_not_replay() {
    for (i, mutation) in [
        "payload=json_set(payload,'$.record.receipt.amount_minor',999)",
        "payload=json_set(payload,'$.record.request.expected_revision',0)",
        "kind='payday'",
        "subject=7",
        "payload=json_set(payload,'$.record.payload_version',2)",
    ]
    .into_iter()
    .enumerate()
    {
        let (p, a, _, _) = fixture(125110 + i as u64);
        let l = publish(&mut p.open(a), a, 1);
        p.sql()
            .execute(
                &format!("UPDATE events SET {mutation} WHERE seq=?"),
                [l.license_seq],
            )
            .unwrap();
        assert!(Sim::open_saved(&p.0, pack(), mind()).is_err(), "{mutation}");
        assert!(Sim::open(&p.0, pack(), mind()).is_err(), "{mutation}");
    }
}

#[test]
fn a_view_does_not_buy_reviews_on_another_channel() {
    let (p, a, _, v) = fixture(125120);
    let mut author = p.open(a);
    let air = publish(&mut author, a, 1);
    let w = window(&author);
    let other = send(
        &mut author,
        a,
        Action::License {
            title_id: air.title_id,
            service: Service::Netflix,
            previous: None,
            window: Some(w),
        },
    )
    .link;
    let start_seq = send(&mut p.open(v), v, start(air, 30)).seq;
    p.tick(30);
    let mut s = p.open(v);
    send(&mut s, v, Action::Confirm { start_seq });
    let review = |link| Action::Review {
        link,
        stars: 4,
        text: "Набережная".into(),
    };
    deny(&mut s, v, review(other));
    send(&mut s, v, review(air));
    send(
        &mut p.open(a),
        a,
        Action::License {
            title_id: air.title_id,
            service: air.service,
            previous: Some(air.license_seq),
            window: None,
        },
    );
    let mut s = p.open(v);
    assert!(
        s.catalog()
            .unwrap()
            .cards
            .iter()
            .all(|c| c.reviews.is_empty())
    );
    send(
        &mut s,
        v,
        Action::RemoveReview {
            title_id: air.title_id,
        },
    );
}

#[test]
fn insufficient_funds_at_confirmation_and_free_right() {
    use aiworld_core::model::GodOp;
    let (p, a, _, v) = fixture(125121);
    let mut s = p.open(a);
    let link = publish(&mut s, a, 1);
    let watch = send(&mut p.open(v), v, start(link, 30));
    p.tick(30);
    p.sim()
        .god(
            vec![v],
            vec![GodOp::SetCash { uah: 0. }],
            "контроль без денег",
        )
        .unwrap();
    let mut s = p.open(v);
    deny(
        &mut s,
        v,
        Action::Confirm {
            start_seq: watch.seq,
        },
    );
    assert_eq!(s.desk().unwrap().catalog.cards[0].position, Some(0));
    assert_eq!(p.sim().world.residents[&a].works[0].income_minor, 0);
    send(
        &mut s,
        v,
        Action::Cancel {
            start_seq: watch.seq,
        },
    );
    let s = p.open(a);
    let mut free = window(&s);
    free.price_minor = 0;
    let next = send(
        &mut p.open(a),
        a,
        Action::License {
            title_id: link.title_id,
            service: Service::Independent,
            previous: None,
            window: Some(free),
        },
    )
    .link;
    let mut success = false;
    for _ in 0..7 {
        p.tick(1440);
        let mut s = p.open(v);
        if let Ok(watch) = s.submit(req(
            &s,
            v,
            Action::Start {
                link: next,
                minutes: 30,
                quoted_minor: 0,
            },
        )) {
            p.tick(30);
            let res = send(
                &mut p.open(v),
                v,
                Action::Confirm {
                    start_seq: watch.receipt.seq,
                },
            );
            assert!(res.completed);
            assert_eq!(res.amount_minor, 0);
            success = true;
            break;
        }
    }
    assert!(success);
}

#[test]
fn in_place_corruption_invalidates_open_readers_and_retries() {
    let (p, a, _, v) = fixture(125130);
    let mut owner = p.open(a);
    let q = req(
        &owner,
        a,
        Action::Release {
            work_id: 1,
            minutes: 30,
            chapter: None,
            service: Service::Independent,
            window: window(&owner),
        },
    );
    let l = owner.submit(q.clone()).unwrap().receipt.link;
    let mut player = p.open(v);
    let start = req(&player, v, start(l, 10));
    assert!(owner.catalog().is_ok());
    assert!(player.desk().is_ok());
    p.sql().execute(
        "UPDATE events SET payload=json_set(payload,'$.record.receipt.amount_minor',999) WHERE seq=?",
        [l.license_seq]
    ).unwrap();
    assert!(owner.catalog().is_err());
    assert!(owner.submit(q).is_err());
    assert!(player.desk().is_err());
    assert!(player.submit(start).is_err());
    assert!(Sim::open_saved(&p.0, pack(), mind()).is_err());
}
