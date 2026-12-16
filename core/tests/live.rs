//! Integration at the real Sim -> SQLite -> SavedReplay boundary, no fake clock.
use aiworld_core::{
    events::Event,
    live::{
        Command::{self, *},
        Intent,
        Reason::{self, *},
        Scope,
    },
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, Tier},
    pack::Pack,
    sim::Sim,
    studio::Founder,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
    time::Instant,
};

struct File(PathBuf);
impl File {
    fn fresh() -> Self {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        Self(std::env::temp_dir().join(format!(
            "live-{}-{}.db",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        )))
    }
}
impl Drop for File {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn create(seed: u64) -> (File, Sim) {
    let db = File::fresh();
    let sim = Sim::create(&db.0, pack(), seed, 24, brain()).unwrap();
    (db, sim)
}
fn scope() -> Scope {
    Scope {
        app_id: 106,
        world_id: "kyiv-126".into(),
    }
}
fn advance(s: &mut Sim, m: i64) {
    s.run_until(s.world.now.plus_minutes(m)).unwrap();
}
fn request(s: &Sim, actor: u32, command: Command) -> Intent {
    Intent {
        world_id: scope().world_id,
        app_id: 106,
        request_id: format!("test-{}", s.world.live.revision()),
        expected_minute: s.world.now.0,
        expected_revision: s.world.live.revision(),
        actor,
        command,
    }
}
fn ask(s: &mut Sim, actor: u32, command: Command, want: Reason) -> i64 {
    let before = s.world.live.revision();
    let r = s
        .live_submit(&scope(), request(s, actor, command.clone()))
        .unwrap();
    assert_eq!(
        r.reason, want,
        "actor {actor}, {command:?} @ {}",
        s.world.now.0
    );
    assert_eq!(r.amount_minor, 0);
    assert_eq!(
        r.accepted,
        matches!(
            want,
            Scheduled
                | Cancelled
                | OnAir
                | Ended
                | Reserved
                | Left
                | Switched
                | Posted
                | Removed
                | Clipped
                | Withdrawn
        )
    );
    assert_eq!(r.revision, before + i64::from(r.accepted));
    assert_eq!(s.world.live.revision(), r.revision);
    if !r.accepted {
        assert_eq!(r.cost_minutes, 0);
        assert!(r.event_refs.is_empty());
        return 0;
    }
    assert_eq!(r.event_refs, [r.revision]);
    r.revision
}
fn roster(s: &Sim) -> [u32; 6] {
    let mut ids = s.world.alive_ids();
    ids.retain(|id| s.world.live_participant(*id, s.world.now));
    // Keep unrelated pre-committed legacy plans out of this assigned cast.
    for (t, event) in s.store.load_events().unwrap() {
        if let Event::ActionResolved { id, actions, .. } = event
            && t.0 + actions.iter().map(|a| a.minutes).sum::<i64>() > s.world.now.0
        {
            ids.retain(|x| *x != id);
        }
    }
    ids[..6].try_into().unwrap()
}
fn announce(start: i64, moderator: Option<u32>, record: bool) -> Command {
    Schedule {
        start,
        minutes: 10,
        moderator,
        record,
        title: "Репетиция <дуэт>".into(),
    }
}
fn panel(s: &Sim) -> Value {
    serde_json::to_value(s.world.live_program(&scope(), None).unwrap()).unwrap()
}
fn card(s: &Sim, show: i64) -> Value {
    panel(s)["shows"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["show"] == show)
        .unwrap()
        .clone()
}
fn reopen(db: &File, s: Sim) -> Sim {
    let old = (s.world.digest(), panel(&s));
    drop(s);
    let next = Sim::open_saved(&db.0, pack(), brain()).unwrap();
    assert_eq!(old, (next.world.digest(), panel(&next)));
    next
}
fn evening(seed: u64) -> (File, Sim) {
    let (db, mut s) = create(seed);
    advance(&mut s, 1200);
    (db, s)
}
fn cash(s: &Sim) -> i64 {
    s.world.residents.values().map(|p| p.cash_minor).sum()
}

fn route(seed: u64, intervene: bool, restart: bool) -> Value {
    let (db, mut s) = evening(seed);
    let [host, v1, v2, v3, later, other] = roster(&s);
    let run = Instant::now();
    let start = s.world.now.0;
    let mut show = 0;
    let mut second = 0;
    let mut scene = 0;
    let mut clip = 0;
    let mut sessions = Vec::new();
    let mut message = 0;
    if intervene {
        show = ask(&mut s, host, announce(start + 1, Some(v2), true), Scheduled);
        second = ask(&mut s, other, announce(start + 1, None, false), Scheduled);
        ask(&mut s, host, Start { show }, Offline);
        ask(&mut s, v1, Watch { show, minutes: 1 }, Offline);
        ask(&mut s, v1, Replay { show, minutes: 1 }, NoRecording);
    }
    advance(&mut s, 1);
    for t in 0..=10 {
        if intervene {
            match t {
                0 => {
                    scene = ask(&mut s, host, Start { show }, OnAir);
                    ask(&mut s, other, Start { show: second }, OnAir);
                    ask(&mut s, host, Watch { show, minutes: 1 }, NoAccess);
                    sessions.push(ask(&mut s, v1, Watch { show, minutes: 5 }, Reserved));
                    ask(&mut s, v1, Clip { show, scene }, Unseen);
                    ask(
                        &mut s,
                        v1,
                        Chat {
                            show,
                            text: "Без минуты".into(),
                        },
                        Unseen,
                    );
                    ask(&mut s, v1, Watch { show, minutes: 5 }, Busy);
                }
                1 => {
                    clip = ask(&mut s, v1, Clip { show, scene }, Clipped);
                    ask(
                        &mut s,
                        v1,
                        Chat {
                            show,
                            text: "Дубль".into(),
                        },
                        SlowMode,
                    );
                    ask(
                        &mut s,
                        host,
                        Chat {
                            show,
                            text: "Второй куплет".into(),
                        },
                        Posted,
                    );
                }
                3 => {
                    sessions.push(ask(&mut s, v2, Watch { show, minutes: 7 }, Reserved));
                    ask(&mut s, v2, Clip { show, scene }, Unseen);
                    message = ask(
                        &mut s,
                        v1,
                        Chat {
                            show,
                            text: "НЕ ПОКАЗЫВАТЬ".into(),
                        },
                        Posted,
                    );
                    ask(&mut s, later, Moderate { show, message }, NoAccess);
                    ask(&mut s, v2, Moderate { show, message }, Unseen);
                }
                4 => {
                    ask(&mut s, v2, Moderate { show, message }, Removed);
                    assert!(!panel(&s).to_string().contains("НЕ ПОКАЗЫВАТЬ"));
                    ask(
                        &mut s,
                        v1,
                        Chat {
                            show,
                            text: "Обход".into(),
                        },
                        NoAccess,
                    );
                    if restart {
                        s = reopen(&db, s)
                    }
                }
                6 => {
                    ask(&mut s, v2, Transfer { show, to: show }, NoAccess);
                    ask(&mut s, v2, Transfer { show, to: second }, Switched);
                    ask(
                        &mut s,
                        v2,
                        Chat {
                            show,
                            text: "В старый чат".into(),
                        },
                        NoAccess,
                    );
                    sessions.push(ask(&mut s, v3, Watch { show, minutes: 4 }, Reserved));
                }
                8 => sessions.push(ask(&mut s, v1, Watch { show, minutes: 2 }, Reserved)),
                9 => {
                    ask(&mut s, v3, Leave { show }, Left);
                }
                10 => {
                    ask(&mut s, v1, Clip { show, scene }, Offline);
                    ask(
                        &mut s,
                        v2,
                        Transfer {
                            show: second,
                            to: show,
                        },
                        Offline,
                    );
                    ask(&mut s, v1, Watch { show, minutes: 1 }, Offline);
                    ask(
                        &mut s,
                        later,
                        Replay {
                            show: second,
                            minutes: 2,
                        },
                        NoRecording,
                    );
                    ask(&mut s, later, Replay { show, minutes: 4 }, Reserved);
                }
                _ => {}
            }
            let segments = [(v1, 0, 5), (v1, 8, 10), (v2, 3, 6), (v3, 6, 9)];
            let count = |m| {
                segments
                    .iter()
                    .filter(|&&(_, a, b)| a <= m && m < b)
                    .count()
            };
            let audience = card(&s, show)["audience"].clone();
            assert_eq!(audience["online"], count(t));
            assert_eq!(audience["peak"], (0..t).map(count).max().unwrap_or(0));
            assert_eq!(
                audience["unique"],
                segments
                    .iter()
                    .filter(|&&(_, a, _)| a < t)
                    .map(|x| x.0)
                    .collect::<std::collections::BTreeSet<_>>()
                    .len()
            );
            assert_eq!(audience["live_minutes"], (0..t).map(count).sum::<usize>());
        }
        if t < 10 {
            advance(&mut s, 1);
        }
    }
    advance(&mut s, 4);
    let elapsed = run.elapsed().as_micros();
    if restart {
        s = reopen(&db, s)
    }
    let data = if intervene {
        let c = card(&s, show);
        assert_eq!(
            c["audience"],
            json!({"online":0,"peak":2,"unique":3,"live_minutes":13,"replay_unique":1,"replay_minutes":4})
        );
        assert_eq!(c["clips"][0]["seq"], clip);
        assert_eq!(c["clips"][0]["scene"], scene);
        assert_eq!(card(&s, second)["audience"]["live_minutes"], 4);
        assert_eq!(c["chat"], json!([]));
        c
    } else {
        assert_eq!(panel(&s)["total"], 0);
        Value::Null
    };
    let audit = Connection::open(&db.0).unwrap();
    let(bytes,rows):(i64,i64)=audit.query_row("SELECT COALESCE(sum(length(CAST(payload AS blob))),0),count(*) FROM events WHERE kind='live'",[],|r|Ok((r.get(0)?,r.get(1)?))).unwrap();
    let out = json!({"seed":seed,"enabled":intervene,"reopen":restart,"elapsed_us":elapsed,
        "cash":cash(&s),"bytes":bytes,"rows":rows,"digest":format!("{:016x}",s.world.digest()),
        "show":data,"entries":sessions});
    println!("TRACE126 {out}");
    out
}
#[test]
fn controlled_worlds() {
    let seeds = if std::env::var_os("LIVE_HOLDOUT").is_some() {
        12651..=12656
    } else {
        12601..=12603
    };
    for seed in seeds {
        let off = route(seed, false, false);
        let off2 = route(seed, false, false);
        let on = route(seed, true, false);
        let again = route(seed, true, false);
        let restarted = route(seed, true, true);
        assert_eq!(off["digest"], off2["digest"]);
        assert_ne!(off["digest"], on["digest"]);
        for key in ["digest", "show", "entries", "bytes", "cash", "rows"] {
            assert_eq!(on[key], again[key]);
            assert_eq!(on[key], restarted[key]);
        }
    }
}

#[test]
fn shift_crossing_and_own_calendar() {
    let (_db, mut s) = create(12610);
    let host = roster(&s)[0];
    s.god(
        vec![host],
        vec![GodOp::SetJob {
            profession: Some("engineer".into()),
            wage_uah: 20_000.0,
        }],
        "Проверка смены",
    )
    .unwrap();
    advance(&mut s, 535);
    let now = s.world.now.0;
    let show = ask(&mut s, host, announce(now, None, true), Scheduled);
    ask(&mut s, host, Start { show }, Shift);
    advance(&mut s, 10);
    assert_eq!(card(&s, show)["phase"], "missed");
    ask(&mut s, host, Start { show }, Offline);
    let viewer = roster(&s)[1];
    ask(&mut s, viewer, Replay { show, minutes: 2 }, NoRecording);
}

#[test]
fn stop_and_withdraw_release_slots_and_redact_sources() {
    let (db, mut s) = evening(12621);
    let [host, v, other, ..] = roster(&s);
    let start = s.world.now.0;
    let show = ask(&mut s, host, announce(start, None, true), Scheduled);
    let scene = ask(&mut s, host, Start { show }, OnAir);
    ask(&mut s, v, Watch { show, minutes: 9 }, Reserved);
    let blocked = s
        .act_now(
            v,
            "Другое дело",
            vec![Primitive::Buy {
                category: "smartphone".into(),
                tier: Tier::Budget,
                seller: None,
            }],
            s.world.now,
        )
        .unwrap();
    assert!(!blocked[0].ok);
    advance(&mut s, 1);
    ask(&mut s, v, Clip { show, scene }, Clipped);
    ask(
        &mut s,
        host,
        Chat {
            show,
            text: "Закрытая после отзыва сцена".into(),
        },
        Posted,
    );
    advance(&mut s, 3);
    ask(&mut s, v, Stop { show }, NoAccess);
    ask(&mut s, host, Stop { show }, Ended);
    assert!(!s.world.live.occupied(v, s.world.now));
    ask(&mut s, v, Replay { show, minutes: 5 }, Invalid);
    ask(&mut s, other, Replay { show, minutes: 4 }, Reserved);
    advance(&mut s, 1);
    ask(&mut s, host, Withdraw { show }, Withdrawn);
    ask(&mut s, v, Replay { show, minutes: 1 }, NoRecording);
    let s = reopen(&db, s);
    assert_eq!(card(&s, show)["audience"]["replay_minutes"], 1);
    assert_eq!(card(&s, show)["clips"], json!([]));
    assert!(!panel(&s).to_string().contains("Закрытая после отзыва"));
    assert!(!s.world.live.occupied(other, s.world.now));
}

#[test]
fn retry_stale_cursor_wrong_scope_and_failed_journal() {
    let (db, mut s) = evening(12624);
    let actor = roster(&s)[0];
    let req = request(&s, actor, announce(s.world.now.0, None, true));
    let mut wrong = scope();
    wrong.world_id.push('x');
    assert_eq!(
        s.live_submit(&wrong, req.clone()).unwrap().reason,
        WrongWorld
    );
    let sql = Connection::open(&db.0).unwrap();
    sql.execute_batch("CREATE TRIGGER interrupted BEFORE INSERT ON events WHEN NEW.kind='live' BEGIN SELECT RAISE(ABORT,'disk'); END;").unwrap();
    let before = s.world.digest();
    assert!(s.live_submit(&scope(), req.clone()).is_err());
    assert_eq!(s.world.digest(), before);
    sql.execute_batch("DROP TRIGGER interrupted").unwrap();
    let receipt = s.live_submit(&scope(), req.clone()).unwrap();
    assert_eq!(receipt.reason, Scheduled);
    let show = receipt.event_refs[0];
    assert!(s.world.live_program(&wrong, None).is_err());
    let mut s = reopen(&db, s);
    let retry = s.live_submit(&scope(), req.clone()).unwrap();
    assert_eq!(retry.reason, Duplicate);
    assert_eq!(retry.cost_minutes, 0);
    assert_eq!(retry.event_refs, [show]);
    let mut conflict = req.clone();
    conflict.command = Start { show };
    assert_eq!(
        s.live_submit(&scope(), conflict).unwrap().reason,
        RequestConflict
    );
    let old = request(&s, actor, Start { show });
    advance(&mut s, 1);
    assert_eq!(s.live_submit(&scope(), old).unwrap().reason, Stale);
    ask(&mut s, actor, Cancel { show }, Cancelled);
    ask(&mut s, actor, Start { show }, Offline);
    drop(s);
    sql.execute(
        "UPDATE events SET payload=json_set(payload,'$.record.intent.actor',99999) WHERE seq=?1",
        [show],
    )
    .unwrap();
    assert!(Sim::open_saved(&db.0, pack(), brain()).is_err());
}

#[test]
fn studio_draft_cannot_receive_requests() {
    let db = File::fresh();
    let mut s = Sim::create_studio(&db.0, pack(), 12625, 4, brain()).unwrap();
    // Same transition as app/src/worlds.rs: create_studio alone selects
    // a generator, it does not mark a draft or generate portraits.
    s.store.meta_set("studio", "pending").unwrap();
    s.cast_batch(
        aiworld_core::casting::CastBrief::Realistic,
        None,
        true,
        |_, _, _| {},
    )
    .unwrap();
    assert!(s.studio_open());
    let roster: Vec<_> = s
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, s.world.now))
        .collect();
    let actor = roster[0].id;
    ask(&mut s, actor, announce(1200, None, true), NoAccess);
    s.start_cast(roster, &format!("{:016x}", s.world.digest()))
        .unwrap();
    let actor = s
        .world
        .alive_ids()
        .into_iter()
        .find(|&id| s.world.live_participant(id, s.world.now))
        .unwrap();
    ask(&mut s, actor, announce(1200, None, true), Scheduled);
    reopen(&db, s);
}
#[test]
fn viewer_misses_a_shift_then_catches_up() {
    let (db, mut s) = create(12630);
    let [worker, ..] = roster(&s);
    let host = s
        .world
        .alive_ids()
        .into_iter()
        .find(|&id| {
            id != worker
                && s.world.live_participant(id, s.world.now)
                && s.world.residents[&id].studying.is_none()
        })
        .unwrap();
    for (id, profession) in [(host, None), (worker, Some("engineer".into()))] {
        s.god(
            vec![id],
            vec![GodOp::SetJob {
                profession,
                wage_uah: 21000.0,
            }],
            "Только контроль расписания",
        )
        .unwrap();
    }
    advance(&mut s, 535);
    let start = s.world.now.0;
    let show = ask(&mut s, host, announce(start, None, true), Scheduled);
    ask(&mut s, host, Start { show }, OnAir);
    ask(&mut s, worker, Watch { show, minutes: 6 }, Shift);
    advance(&mut s, 5);
    ask(&mut s, worker, Watch { show, minutes: 1 }, Shift);
    advance(&mut s, 660);
    assert_eq!(card(&s, show)["audience"]["unique"], 0);
    ask(&mut s, worker, Replay { show, minutes: 4 }, Reserved);
    advance(&mut s, 4);
    let s = reopen(&db, s);
    assert_eq!(card(&s, show)["audience"]["replay_minutes"], 4);
    assert_eq!(card(&s, show)["audience"]["unique"], 0);
}

#[test]
fn boundary_and_request_abuse() {
    let (db, mut s) = evening(12633);
    let [host, v, ..] = roster(&s);
    let start = s.world.now.0;
    for bad in [i64::MAX, -5, start - 1] {
        ask(&mut s, host, announce(bad, None, true), Invalid);
    }
    ask(&mut s, host, announce(start, Some(host), true), NoAccess);
    let show = ask(&mut s, host, announce(start, None, true), Scheduled);
    ask(&mut s, host, announce(start + 9, None, true), Busy);
    ask(&mut s, host, announce(start + 10, None, true), Scheduled);
    let scene = ask(&mut s, host, Start { show }, OnAir);
    ask(&mut s, v, Watch { show, minutes: 0 }, Invalid);
    ask(&mut s, v, Watch { show, minutes: 3 }, Reserved);
    ask(&mut s, v, Leave { show }, Left);
    let old = s.world.now;
    assert!(s.world.live_connection(&scope(), v).is_none());
    assert_eq!(card(&s, show)["audience"]["online"], 0);
    advance(&mut s, 1);
    assert_eq!(card(&s, show)["audience"]["unique"], 0);
    assert!(s.act_now(v, "Задним числом", vec![], old).is_err());
    ask(&mut s, v, Watch { show, minutes: 4 }, Reserved);
    assert_eq!(
        s.world.live_connection(&scope(), v),
        Some((show, start + 5))
    );
    let foreign = Scope {
        app_id: 5,
        ..scope()
    };
    assert!(s.world.live_connection(&foreign, v).is_none());
    let mut foreign_req = request(&s, v, Leave { show });
    foreign_req.app_id = 5;
    assert_eq!(
        s.live_submit(&foreign, foreign_req).unwrap().reason,
        WrongWorld
    );
    advance(&mut s, 1);
    ask(&mut s, v, Clip { show, scene }, Unseen);
    ask(
        &mut s,
        v,
        Chat {
            show,
            text: "\u{202e}данные".into(),
        },
        Invalid,
    );
    ask(
        &mut s,
        v,
        Chat {
            show,
            text: "Текст".repeat(50),
        },
        Invalid,
    );
    ask(
        &mut s,
        v,
        Chat {
            show,
            text: "Новая строка".into(),
        },
        Posted,
    );
    let s = reopen(&db, s);
    let seq = s.world.live.revision();
    drop(s);
    let sql = Connection::open(&db.0).unwrap();
    sql.execute("UPDATE events SET kind='effects' WHERE seq=?1", [seq])
        .unwrap();
    assert!(Sim::open_saved(&db.0, pack(), brain()).is_err());
}

#[test]
fn cursor_is_shared_by_two_controllers() {
    let (db, mut a) = evening(12635);
    let mut b = Sim::open_saved(&db.0, pack(), brain()).unwrap();
    let actor = roster(&a)[0];
    let now = a.world.now.0;
    ask(&mut a, actor, announce(now, None, true), Scheduled);
    let intent = request(&b, actor, announce(now + 10, None, true));
    assert_eq!(b.live_submit(&scope(), intent).unwrap().reason, Stale);
    assert_eq!(panel(&b)["total"], 0);
    let b = Sim::open_saved(&db.0, pack(), brain()).unwrap();
    assert_eq!(panel(&b)["total"], 1);
}
