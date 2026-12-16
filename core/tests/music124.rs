#[path = "../../lab/internet-2027/124-music/fixtures.rs"]
mod fixtures;
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, GodOp, Primitive},
    music::{Access, Action, Document, End, Reason, Service::*},
    pack::Pack,
    sim::Sim,
};
use fixtures::*;
use rusqlite::Connection;
use serde_json::{Value, json};
use std::path::Path;

fn scenario(seed: u64) -> Value {
    let dir = Temp::new();
    let path = dir.0.join("a.db");
    let mut s = make(&path, seed);
    // The synthetic listener group is assigned, not sampled for wealth.
    // Settle all ordinary R6 spending first. Give both arms the SAME listening
    // budget immediately before the fork; do not bypass the money check.
    let pre_funding = (2..=6)
        .map(|id| s.world.residents[&id].cash_minor)
        .collect::<Vec<_>>();
    s.god(
        (2..=6).collect(),
        vec![GodOp::SetCash { uah: 1.0 }],
        "Только контрольная оплата: одинаково в обеих копиях",
    )
    .unwrap();
    let before = s.world.digest();
    let control = dir.0.join("control.db");
    s.fork(&control, None).unwrap();
    let sp = accept(&mut s, 1, publish(Spotify, None));
    let ap = accept(&mut s, 1, publish(AppleMusic, Some(2)));
    let sc = accept(&mut s, 1, publish(Soundcloud, None));
    let pick = accept(&mut s, 7, list(sp, true));
    let cash = |s: &Sim| {
        (1..=8)
            .map(|id| s.world.residents[&id].cash_minor)
            .collect::<Vec<_>>()
    };
    let money = cash(&s);
    assert_eq!(&money[1..6], &[100, 100, 100, 100, 100]);
    let work_income = s.world.residents[&1].works[0].income_minor;
    let mut refs = vec![];
    let mut busy = vec![];
    let start_minute = s.world.now.0;
    for (i, (site, who)) in [
        (sp, 2),
        (sp, 3),
        (sp, 4),
        (ap, 3),
        (ap, 4),
        (ap, 5),
        (ap, 6),
        (sc, 3),
        (sc, 4),
        (sc, 3),
    ]
    .into_iter()
    .enumerate()
    {
        // An assigned play is not an entitlement. Preserve any Busy refusal
        // (held-out 12433), then wait on the actual clock without changing
        // the schedule, listener, seed or required completion count.
        let start = loop {
            let revision = s.world.journal_revision;
            let digest = s.world.digest();
            let out = command(&mut s, who, begin(site, (site == sp).then_some(pick), 3));
            if out.reason != Reason::Busy {
                assert_eq!(out.reason, Reason::Applied, "{out:?}");
                break out.event_refs[0];
            }
            assert!(!out.accepted && out.event_refs.is_empty());
            assert_eq!((out.amount_minor, out.cost_minutes), (0, 0));
            assert_eq!(
                (revision, digest),
                (s.world.journal_revision, s.world.digest())
            );
            assert!(busy.len() < 240, "no slot for {who} in twelve hours");
            busy.push((who, s.world.now.0, revision));
            advance(&mut s, 3);
        };
        if i == 0 {
            assert_eq!(command(&mut s, who, close(start)).reason, Reason::TooEarly);
            assert_eq!(
                command(&mut s, who, begin(site, None, 3)).reason,
                Reason::Busy
            );
            assert_eq!(view(&s, Spotify)["releases"][0]["service_listeners"], 0);
            drop(s);
            s = open(&path);
        }
        advance(&mut s, 3);
        let req = request(&s, who, close(start));
        let shot = s.music_command(player(who), req.clone()).unwrap();
        assert_eq!(end(&shot), End::Complete);
        assert_eq!((shot.amount_minor, shot.cost_minutes), (5, 3));
        let seq = shot.event_refs[0];
        refs.push((site, who, start, seq));
        let digest = s.world.digest();
        if i == 0 {
            drop(s);
            s = open(&path);
        }
        let retry = s.music_command(player(who), req).unwrap();
        assert_eq!(retry.reason, Reason::Replayed);
        assert_eq!(retry.event_refs, vec![seq]);
        assert_eq!(digest, s.world.digest());
    }
    assert_eq!(
        command(&mut s, 3, begin(sc, None, 1)).reason,
        Reason::Budget
    );
    let after = cash(&s);
    let delta = after
        .iter()
        .zip(&money)
        .map(|(x, y)| x - y)
        .collect::<Vec<_>>();
    assert_eq!(delta, vec![47, -5, -20, -15, -5, -5, 3, 0]);
    assert_eq!(
        s.world.residents[&1].works[0].income_minor - work_income,
        47
    );
    let v = view(&s, AppleMusic);
    let a = &v["releases"][0]["visible_releases"];
    assert_eq!(
        a,
        &json!({"unique":5,"spotify":3,"apple_music":4,"soundcloud":2,"spotify_apple":2,
         "spotify_soundcloud":2,"apple_soundcloud":2,"all_three":2,"completions":10})
    );
    assert_eq!(v["releases"][0]["album"]["title"], "Линия воды");
    assert_eq!(v["releases"][0]["media"], "description_only");
    assert!(v.get("player").is_none());
    let mut off = open(&control);
    assert_eq!(before, off.world.digest());
    let elapsed = 30 + 3 * busy.len() as i64;
    assert_eq!(s.world.now.0 - start_minute, elapsed);
    advance(&mut off, elapsed);
    assert_eq!(off.world.now, s.world.now);
    assert_eq!(cash(&off), money);
    let spent = delta.iter().filter(|x| **x < 0).sum::<i64>();
    let removed = accept(&mut s, 1, Action::Remove { target: sp });
    assert!(view(&s, Spotify)["releases"].as_array().unwrap().is_empty());
    assert!(
        view(&s, Spotify)["playlists"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    assert_eq!(
        command(&mut s, 2, begin(sp, Some(pick), 3)).reason,
        Reason::Unavailable
    );
    assert_eq!(
        view(&s, AppleMusic)["releases"][0]["visible_releases"]["unique"],
        4
    );
    assert_eq!(cash(&s), after);
    let digest = s.world.digest();
    drop(s);
    let mut reopened = open(&path);
    assert_eq!(digest, reopened.world.digest());
    assert_eq!(cash(&reopened), after);
    advance(&mut reopened, 30 * 1440);
    let later = reopened.world.digest();
    drop(reopened);
    assert_eq!(open(&path).world.digest(), later);
    if let Ok(folder) = std::env::var("MUSIC_EXPORT") {
        std::fs::copy(path, Path::new(&folder).join(format!("assigned-{seed}.db"))).unwrap();
        drop(off);
        std::fs::copy(
            control,
            Path::new(&folder).join(format!("control-{seed}.db")),
        )
        .unwrap();
    }
    json!({"seed":seed,"assigned":true,"balances_before_fixture":pre_funding,"assigned_minor_each":100,"base":format!("{before:016x}"),"closed":refs,
         "withdrawal_seq":removed,"audience_before_removal":a,"paid_minor":-spent,"cash_delta":delta,
         "minutes":30,"elapsed":elapsed,"busy":busy,"after":format!("{digest:016x}"),"after_30_days":format!("{later:016x}")})
}

#[test]
fn trace_and_independent_worlds() {
    let seed = std::env::var("MUSIC_SEED")
        .unwrap_or("12401".into())
        .parse()
        .unwrap();
    let trace = scenario(seed);
    if seed == 12433 {
        // First clean run of this exact world failed at revision 2270.
        assert_eq!(trace["busy"][0][2], 2270);
    }
    println!("TRACE124 {trace}");
}

#[test]
fn recommendations_and_private_lists() {
    let temp = Temp::new();
    let mut s = make(&temp.0.join("music.db"), 12402);
    let sp = accept(&mut s, 1, publish(Spotify, None));
    let sc = accept(&mut s, 1, publish(Soundcloud, None));
    let ap = accept(&mut s, 1, publish(AppleMusic, Some(2)));
    let other = accept(&mut s, 8, publish(Spotify, None));
    let newest = accept(&mut s, 8, publish(Soundcloud, None));
    accept(&mut s, 8, publish(AppleMusic, None));
    assert_eq!(view(&s, Spotify)["releases"][0]["release"], other);
    assert_eq!(view(&s, AppleMusic)["releases"][0]["release"], ap);
    assert_eq!(view(&s, Soundcloud)["releases"][0]["release"], newest);
    let private = accept(&mut s, 7, list(sp, false));
    let v = view(&s, Spotify);
    assert_eq!(v["releases"][0]["release"], other);
    assert!(v["playlists"].as_array().unwrap().is_empty());
    assert!(!v.to_string().contains("К вечеру"));
    assert_eq!(
        command(&mut s, 2, begin(sp, Some(private), 3)).reason,
        Reason::Unavailable
    );
    let a = accept(&mut s, 7, list(sp, true));
    assert_eq!(view(&s, Spotify)["releases"][0]["release"], sp);
    assert_eq!(
        command(&mut s, 2, begin(sc, Some(a), 3)).reason,
        Reason::Unavailable
    );
    let q = accept(&mut s, 2, begin(newest, None, 3));
    advance(&mut s, 3);
    assert_eq!(end(&command(&mut s, 2, close(q))), End::Complete);
    assert_eq!(view(&s, Soundcloud)["releases"][0]["release"], sc);
    assert_eq!(
        view(&s, Spotify)["releases"][0]["visible_releases"]["unique"],
        0
    );
    let old_digest = s.world.digest();
    let artist = s
        .music_catalog(Access::Observer(WORLD), Spotify, Some(8), 0)
        .unwrap();
    assert_eq!(artist["releases"].as_array().unwrap().len(), 1);
    assert_eq!(artist["releases"][0]["artist"], 8);
    assert_eq!(s.world.digest(), old_digest);
    accept(&mut s, 7, Action::Remove { target: a });
    assert_eq!(view(&s, Spotify)["releases"][0]["release"], other);
}

#[test]
fn silence_denials_and_interruptions() {
    let dir = Temp::new();
    let mut s = make(&dir.0.join("music.db"), 12401);
    let sp = accept(&mut s, 1, publish(Spotify, None));
    assert_eq!(
        command(&mut s, 1, publish(Spotify, None)).reason,
        Reason::Conflict
    );
    assert_eq!(
        command(
            &mut s,
            1,
            Action::Release {
                song: 1,
                album: None,
                service: AppleMusic,
                document: Some(Document {
                    world_id: WORLD.into(),
                    kind: "document".into(),
                    id: 1,
                    version: 1
                })
            }
        )
        .reason,
        Reason::Unavailable
    );
    assert_eq!(
        command(&mut s, 1, begin(sp, None, 3)).reason,
        Reason::Unavailable
    );
    assert_eq!(
        command(&mut s, 2, begin(sp, None, 4)).reason,
        Reason::Invalid
    );
    assert_eq!(
        command(&mut s, 2, Action::Remove { target: sp }).reason,
        Reason::Unavailable
    );
    let a = accept(&mut s, 2, begin(sp, None, 2));
    advance(&mut s, 2);
    let receipt = command(&mut s, 2, close(a));
    assert_eq!(end(&receipt), End::Skipped);
    assert_eq!((receipt.cost_minutes, receipt.amount_minor), (2, 0));
    let b = accept(&mut s, 2, begin(sp, None, 3));
    advance(&mut s, 1);
    let receipt = command(
        &mut s,
        2,
        Action::Close {
            start: b,
            cancel: true,
        },
    );
    assert_eq!(end(&receipt), End::Cancelled);
    assert_eq!((receipt.cost_minutes, receipt.amount_minor), (1, 0));
    let c = accept(&mut s, 2, begin(sp, None, 3));
    advance(&mut s, 1);
    let res = s
        .act_now(
            2,
            "отдохнуть",
            vec![Primitive::SpendTime {
                activity: Activity::Relax,
                minutes: 30,
            }],
            s.world.now,
        )
        .unwrap();
    assert!(res[0].ok);
    advance(&mut s, 2);
    let receipt = command(&mut s, 2, close(c));
    assert_eq!(end(&receipt), End::Interrupted);
    assert_eq!((receipt.cost_minutes, receipt.amount_minor), (1, 0));
    assert_eq!(command(&mut s, 2, begin(sp, None, 3)).reason, Reason::Busy);
    let d = accept(&mut s, 5, begin(sp, None, 3));
    s.god(vec![5], vec![GodOp::SetCash { uah: 0.04 }], "Ушли деньги")
        .unwrap();
    advance(&mut s, 3);
    assert_eq!(end(&command(&mut s, 5, close(d))), End::InsufficientFunds);
    assert_eq!(
        command(&mut s, 5, begin(sp, None, 3)).reason,
        Reason::InsufficientFunds
    );
    assert_eq!(view(&s, Spotify)["releases"][0]["service_completions"], 0);
    let e = accept(&mut s, 6, begin(sp, None, 3));
    accept(&mut s, 1, Action::Remove { target: sp });
    advance(&mut s, 3);
    let o = command(&mut s, 6, close(e));
    assert_eq!(end(&o), End::Unavailable);
    assert_eq!((o.amount_minor, o.cost_minutes), (0, 0));
    assert_eq!(
        open(&dir.0.join("music.db")).world.digest(),
        s.world.digest()
    );
}

#[test]
fn permissions_concurrency_fault_and_changed_payload() {
    let dir = Temp::new();
    let db = dir.0.join("music.db");
    let mut s = make(&db, 12402);
    let mut twin = open(&db);
    let req = request(&s, 1, publish(Spotify, None));
    for access in [
        Access::Disabled,
        Access::Observer(WORLD),
        player(8),
        Access::Player {
            world_id: "other",
            actor: 1,
        },
    ] {
        assert!(!s.music_command(access, req.clone()).unwrap().accepted);
    }
    let orig = s.world.digest();
    let c = Connection::open(&db).unwrap();
    c.execute_batch("CREATE TRIGGER stop_music BEFORE INSERT ON events WHEN NEW.kind='music' BEGIN SELECT RAISE(ABORT,'fault'); END;").unwrap();
    assert!(s.music_command(player(1), req.clone()).is_err());
    assert_eq!(s.world.digest(), orig);
    c.execute_batch("DROP TRIGGER stop_music").unwrap();
    let id = s.music_command(player(1), req.clone()).unwrap().event_refs[0];
    assert!(
        twin.music_catalog(Access::Observer(WORLD), Spotify, None, 0)
            .is_err()
    );
    assert_eq!(
        twin.music_command(player(1), req.clone()).unwrap().reason,
        Reason::Stale
    );
    let mut changed = req.clone();
    changed.action = publish(Soundcloud, None);
    assert_eq!(
        s.music_command(player(1), changed).unwrap().reason,
        Reason::Conflict
    );
    let q = accept(&mut s, 2, begin(id, None, 3));
    advance(&mut s, 3);
    let p = request(&s, 2, close(q));
    c.execute_batch("CREATE TRIGGER stop_pay AFTER INSERT ON events WHEN NEW.kind='music' BEGIN SELECT RAISE(ABORT,'payment fault'); END;").unwrap();
    let digest = s.world.digest();
    assert!(s.music_command(player(2), p.clone()).is_err());
    assert_eq!(s.world.digest(), digest);
    assert_eq!(open(&db).world.digest(), digest);
    c.execute_batch("DROP TRIGGER stop_pay").unwrap();
    let payment = s.music_command(player(2), p.clone()).unwrap().event_refs[0];
    let mut replay = open(&db);
    assert_eq!(
        replay.music_command(player(2), p).unwrap().reason,
        Reason::Replayed
    );
    c.execute("UPDATE events SET payload=json_set(payload,'$.record.effect.result.author_minor',99) WHERE seq=?1",[payment]).unwrap();
    assert!(
        Sim::open_saved(
            &db,
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
                .unwrap(),
            Brain::new(Box::new(MockMind), CacheMode::Record)
        )
        .is_err()
    );
}

#[test]
fn late_cancel_cross_actor_id_and_retracted_playlist() {
    let temp = Temp::new();
    let file = temp.0.join("a.db");
    let mut s = make(&file, 12401);
    let req = request(&s, 1, publish(Spotify, None));
    let sp = s.music_command(player(1), req.clone()).unwrap().event_refs[0];
    let mut other = request(&s, 8, publish(Spotify, None));
    other.request_id = req.request_id;
    assert_eq!(
        s.music_command(player(8), other).unwrap().reason,
        Reason::Conflict
    );
    let list = accept(&mut s, 7, list(sp, true));
    let a = accept(&mut s, 2, begin(sp, Some(list), 3));
    advance(&mut s, 1);
    accept(&mut s, 7, Action::Remove { target: list });
    advance(&mut s, 2);
    let r = command(&mut s, 2, close(a));
    assert_eq!(end(&r), End::Unavailable);
    assert_eq!((r.amount_minor, r.cost_minutes), (0, 1));
    let start = accept(&mut s, 2, begin(sp, None, 3));
    advance(&mut s, 3);
    let r = command(
        &mut s,
        2,
        Action::Close {
            start,
            cancel: true,
        },
    );
    assert_eq!(r.reason, Reason::TooLate);
    assert_eq!(r.amount_minor, 0);
    assert_eq!(view(&s, Spotify)["releases"][0]["service_completions"], 0);
    let receipt = command(&mut s, 2, close(start));
    assert_eq!(receipt.amount_minor, 5);
    assert_eq!(command(&mut s, 2, close(start)).reason, Reason::Unavailable);
    assert_eq!(open(&file).world.digest(), s.world.digest());
}

#[test]
fn first_failure_ordinary_spending_can_prevent_an_assigned_listen() {
    let temp = Temp::new();
    let mut s = make(&temp.0.join("unfunded.db"), 12401);
    let sp = accept(&mut s, 1, publish(Spotify, None));
    let mut blocked = 0;
    for id in 2..=6 {
        let balance = s.world.residents[&id].cash_minor;
        if balance >= 5 {
            continue;
        }
        let digest = s.world.digest();
        let seq = s.world.journal_revision;
        let out = command(&mut s, id, begin(sp, None, 3));
        println!(
            "UNFUNDED124 id={id} balance={balance} reason={:?}",
            out.reason
        );
        assert_eq!(out.reason, Reason::InsufficientFunds);
        assert_eq!((out.amount_minor, out.cost_minutes), (0, 0));
        assert_eq!(seq, s.world.journal_revision);
        assert_eq!(digest, s.world.digest());
        blocked += 1;
    }
    assert!(blocked > 0);
}

#[test]
fn reissue_cannot_resurrect_an_old_session_or_playlist_and_deadlines_survive_reload() {
    let dir = Temp::new();
    let file = dir.0.join("reissue.db");
    let mut s = make(&file, 12401);
    let old = accept(&mut s, 1, publish(Spotify, None));
    let pick = accept(&mut s, 7, list(old, true));
    let start = accept(&mut s, 2, begin(old, Some(pick), 3));
    advance(&mut s, 1);
    accept(&mut s, 1, Action::Remove { target: old });
    let new = accept(&mut s, 1, publish(Spotify, None));
    assert_ne!(old, new);
    drop(s);
    let mut s = open(&file);
    advance(&mut s, 2);
    let cancelled = command(&mut s, 2, close(start));
    assert_eq!(end(&cancelled), End::Unavailable);
    assert_eq!((cancelled.cost_minutes, cancelled.amount_minor), (1, 0));
    assert_eq!(
        command(&mut s, 2, begin(new, Some(pick), 3)).reason,
        Reason::Unavailable
    );
    let valid = accept(&mut s, 2, begin(new, None, 3));
    advance(&mut s, 3 + 1440);
    drop(s);
    let mut s = open(&file);
    let before = s.world.residents[&2].cash_minor;
    let expired = command(&mut s, 2, close(valid));
    assert_eq!(end(&expired), End::Expired);
    assert_eq!((expired.cost_minutes, expired.amount_minor), (3, 0));
    assert_eq!(s.world.residents[&2].cash_minor, before);
    let card = s.music_catalog(player(2), Spotify, None, 0).unwrap();
    assert_eq!(card["releases"][0]["service_listeners"], 0);
    assert_eq!(card["player"]["remaining_minutes"], 12);
    assert!(card["player"]["pending"].is_null());
    assert_eq!(open(&file).world.digest(), s.world.digest());
}
