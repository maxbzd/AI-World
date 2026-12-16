use super::*;
use aiworld_core::{
    attention::{Mode, Signal},
    life::Booking,
    model::{Activity, Occupation, WorkSchedule},
    time::SimTime,
    world::OwnedItem,
};
use rusqlite::Connection;
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicUsize, Ordering},
};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let d = std::env::temp_dir().join(format!(
            "attention95-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&d).unwrap();
        Self(d)
    }
    fn db(&self) -> PathBuf {
        self.0.join("synthetic.sqlite")
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

// Only controlled cases use gifts; the paired runs use real catalog purchases.
fn fixture(dir: &Temp) -> Result<Sim> {
    let mut sim = Sim::create(&dir.db(), pack()?, 95002, 4, brain())?;
    let mut ops = vec![
        GodOp::SetJob {
            profession: Some("engineer".into()),
            wage_uah: 25_000.0,
        },
        GodOp::SetAge { years: 30 },
    ];
    for category in [
        "smartphone",
        "mobile_plan_month",
        "desktop_pc",
        "internet_home_month",
    ] {
        ops.push(GodOp::GiveItem {
            category: category.into(),
            tier: Tier::Standard,
        });
    }
    sim.god(vec![PERSON], ops, "№95: контрольные предметы")?;
    let me = &sim.world.residents[&PERSON];
    sim.god(
        vec![GUEST],
        vec![GodOp::MoveCity {
            city: me.city.clone(),
            district: me.district.clone(),
        }],
        "№95: общий дом",
    )?;
    sim.run_until(SimTime(420))?;
    for actor in [PERSON, GUEST] {
        assert!(send(&mut sim, actor, consent(true))?.accepted);
    }
    Ok(sim)
}
fn check(sim: &Sim, cmd: Command) -> Result<(), Reason> {
    sim.world.attention_check(WORLD, &ask(sim, PERSON, cmd))
}
fn check_at(sim: &mut Sim, t: i64, cmd: Command) -> Result<(), Reason> {
    // Pure boundary tests: no simulated event or write.
    let old = sim.world.now;
    sim.world.now = SimTime(t);
    let result = check(sim, cmd);
    sim.world.now = old;
    result
}
fn share(device: Device, allow: bool) -> Command {
    Command::Share {
        device,
        guest: GUEST,
        allow,
    }
}
fn open(n: u16) -> Command {
    usage(1, PHONE, Use::Open, n)
}

#[test]
fn five_products_negative_controls_and_exact_budget() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let mut separate = [0u16; 5];
    let (mut sum, mut actual) = (0, 0);
    for (i, ledger) in separate.iter_mut().enumerate() {
        sim.run_until(SimTime(420 + 20 * i as i64))?;
        if *ledger + 20 <= 60 {
            *ledger += 20;
        }
        if sum + 20 <= 60 {
            sum += 20;
        }
        let reply = send(&mut sim, PERSON, usage(1 + i as u64, PHONE, Use::Open, 20))?;
        assert_eq!(reply.accepted, i < 3);
        actual += reply.cost_minutes;
    }
    assert_eq!((separate.iter().sum::<u16>(), sum, actual), (100, 60, 60));
    assert_eq!(
        sim.world.attention.reserved_today(PERSON, sim.world.now),
        60
    );
    assert_eq!(
        check(&sim, usage(7, PC, Use::Browse, 1)),
        Err(Reason::DailyLimit)
    );
    assert_eq!(
        check_at(&mut sim, 1440 + 420, usage(5, PHONE, Use::Open, 60)),
        Ok(())
    );
    Ok(())
}

#[test]
fn simultaneous_requests_share_person_and_device_after_restart() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    for device in [Device::Phone, Device::Computer] {
        assert!(send(&mut sim, PERSON, share(device, true))?.accepted);
    }
    let (mut accepted, mut sum_only) = (0, 0);
    for i in 1..=5 {
        let device = if i % 2 == 1 { PHONE } else { PC };
        if sum_only < 3 {
            sum_only += 1;
        }
        accepted += u32::from(send(&mut sim, PERSON, usage(i, device, Use::Open, 20))?.accepted);
    }
    assert_eq!((sum_only, accepted), (3, 1));
    drop(sim);
    let mut sim = reopen(&dir.db())?;
    assert_eq!(
        send(&mut sim, GUEST, usage(6, PHONE, Use::Open, 1))?.reason,
        Reason::DeviceBusy
    );
    assert!(send(&mut sim, GUEST, usage(6, PC, Use::Open, 30))?.accepted);
    assert!(sim.world.attention.occupied(GUEST, sim.world.now));
    sim.run_until(SimTime(440))?;
    assert_eq!(
        check(&sim, usage(1, PC, Use::Video, 1)),
        Err(Reason::DeviceBusy)
    );
    sim.run_until(SimTime(450))?;
    assert!(send(&mut sim, PERSON, share(Device::Computer, false))?.accepted);
    assert_eq!(
        send(&mut sim, GUEST, usage(6, PC, Use::Open, 1))?.reason,
        Reason::NoAccess
    );
    assert!(send(&mut sim, GUEST, usage(1, PHONE, Use::Browse, 10))?.accepted);
    assert_eq!(
        check(&sim, usage(2, PHONE, Use::Open, 1)),
        Err(Reason::DeviceBusy)
    );
    Ok(())
}

#[test]
fn sleep_shift_and_meeting_boundaries() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    for (t, n, expected) in [
        (419, 1, Err(Reason::Asleep)),
        (420, 1, Ok(())),
        (539, 1, Ok(())),
        (539, 2, Err(Reason::Shift)),
        (540, 1, Err(Reason::Shift)),
        (1019, 1, Err(Reason::Shift)),
        (1379, 1, Ok(())),
        (1379, 2, Err(Reason::Asleep)),
        (1380, 1, Err(Reason::Asleep)),
    ] {
        assert_eq!(check_at(&mut sim, t, open(n)), expected, "{t}");
    }
    let me = sim.world.residents.get_mut(&PERSON).unwrap();
    me.studying = None;
    me.occupation = Some(Occupation {
        field: "simulation".into(),
        schedule: WorkSchedule::Shifts,
    });
    assert_eq!(check_at(&mut sim, 1199, open(1)), Err(Reason::Shift));
    assert!(check_at(&mut sim, 1200, open(1)).is_ok());
    assert!(check_at(&mut sim, 2 * 1440 + 720, open(1)).is_ok());
    sim.world.paths.entry(PERSON).or_default().booking = Some(Booking {
        host: GUEST,
        guest: PERSON,
        when: SimTime(450),
        place: "дом".into(),
    });
    assert!(check(&sim, open(30)).is_ok());
    assert_eq!(check(&sim, open(31)), Err(Reason::Meeting));
    Ok(())
}

#[test]
fn crossing_trip_call_passenger_and_driver() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    assert!(
        send(
            &mut sim,
            PERSON,
            Command::Journey {
                start_minute: 430,
                duration_minutes: 20,
                mode: Mode::Passenger
            }
        )?
        .accepted
    );
    assert_eq!(
        check(&sim, usage(7, PHONE, Use::Call, 11)),
        Err(Reason::Travel)
    );
    assert!(send(&mut sim, PERSON, usage(7, PHONE, Use::Call, 10))?.accepted);
    sim.run_until(SimTime(430))?;
    assert_eq!(
        check(&sim, usage(2, PC, Use::Browse, 3)),
        Err(Reason::Travel)
    );
    assert!(send(&mut sim, PERSON, usage(2, PHONE, Use::Browse, 20))?.accepted);
    sim.run_until(SimTime(450))?;
    assert!(check(&sim, usage(7, PHONE, Use::Call, 1)).is_ok());
    assert!(
        send(
            &mut sim,
            PERSON,
            Command::Journey {
                start_minute: 450,
                duration_minutes: 20,
                mode: Mode::Driver
            }
        )?
        .accepted
    );
    drop(sim);
    let mut sim = reopen(&dir.db())?;
    assert_eq!(
        check(&sim, usage(2, PHONE, Use::Browse, 1)),
        Err(Reason::Travel)
    );
    assert!(send(&mut sim, PERSON, usage(2, PHONE, Use::Delivery, 0))?.accepted);
    assert_eq!(
        sim.world.attention.reserved_today(PERSON, sim.world.now),
        30
    );
    Ok(())
}

#[test]
fn week_offline_and_weak_link_are_not_free_access() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let start = sim.world.now;
    for device in [Device::Phone, Device::Computer] {
        assert!(
            send(
                &mut sim,
                PERSON,
                Command::Link {
                    device,
                    signal: Signal::Offline,
                    duration_minutes: 7 * 1440
                }
            )?
            .accepted
        );
    }
    let read = usage(5, PHONE, Use::Browse, 2);
    let delivery = usage(5, PC, Use::Delivery, 0);
    for i in 0..7 {
        sim.run_until(start.plus_days(i))?;
        assert_eq!(send(&mut sim, PERSON, read)?.reason, Reason::Offline);
        assert_eq!(send(&mut sim, PERSON, delivery)?.reason, Reason::Offline);
        if i == 3 {
            drop(sim);
            sim = reopen(&dir.db())?;
        }
    }
    sim.run_until(start.plus_days(7).plus_minutes(-1))?;
    assert_eq!(send(&mut sim, PERSON, delivery)?.reason, Reason::Offline);
    sim.run_until(start.plus_days(7))?;
    assert!(send(&mut sim, PERSON, delivery)?.accepted);
    assert!(
        send(
            &mut sim,
            PERSON,
            Command::Link {
                device: Device::Phone,
                signal: Signal::Weak,
                duration_minutes: 8
            }
        )?
        .accepted
    );
    for what in [Use::Video, Use::Call] {
        assert_eq!(
            check(&sim, usage(5, PHONE, what, 1)),
            Err(Reason::WeakSignal)
        );
    }
    assert!(send(&mut sim, PERSON, read)?.accepted);
    sim.run_until(start.plus_days(7).plus_minutes(8))?;
    assert!(send(&mut sim, PERSON, usage(5, PHONE, Use::Video, 1))?.accepted);
    Ok(())
}

#[test]
fn expired_tariff_and_future_purchase_are_unavailable() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let me = sim.world.residents.get_mut(&PERSON).unwrap();
    me.items.retain(|i| i.category != "mobile_plan_month");
    assert_eq!(check(&sim, open(1)), Err(Reason::Offline));
    sim.world
        .residents
        .get_mut(&PERSON)
        .unwrap()
        .items
        .push(OwnedItem {
            category: "mobile_plan_month".into(),
            tier: Tier::Standard,
            bought_at: SimTime(430),
            valid_days: 1,
        });
    assert_eq!(check(&sim, open(1)), Err(Reason::Offline));
    assert!(check_at(&mut sim, 1440 + 420, open(10)).is_ok());
    assert_eq!(
        check_at(&mut sim, 1440 + 420, open(11)),
        Err(Reason::Offline)
    );
    assert_eq!(
        check_at(&mut sim, 1440 + 430, open(1)),
        Err(Reason::Offline)
    );
    Ok(())
}

#[test]
fn invalid_inputs_and_decline_have_no_effect() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let before = sim.world.attention.revision();
    for cmd in [
        open(0),
        open(u16::MAX),
        usage(0, PC, Use::Video, 1),
        usage(1 << 53, PHONE, Use::Browse, 1),
        usage(1, PHONE, Use::Delivery, 1),
        Command::Journey {
            start_minute: i64::MAX,
            duration_minutes: 1,
            mode: Mode::Driver,
        },
    ] {
        assert_eq!(send(&mut sim, PERSON, cmd)?.reason, Reason::Invalid);
    }
    assert_eq!(before, sim.world.attention.revision());
    assert_eq!(
        send(
            &mut sim,
            GUEST,
            usage(
                1,
                Endpoint {
                    owner: GUEST,
                    device: Device::Phone
                },
                Use::Browse,
                3
            )
        )?
        .reason,
        Reason::NoDevice
    );
    assert_eq!(send(&mut sim, GUEST, open(1))?.reason, Reason::NoAccess);
    assert!(send(&mut sim, PERSON, consent(false))?.accepted);
    for cmd in [open(10), usage(2, PHONE, Use::Delivery, 0)] {
        let r = send(&mut sim, PERSON, cmd)?;
        assert_eq!(
            (r.accepted, r.reason, r.cost_minutes, r.amount_minor),
            (false, Reason::Declined, 0, 0)
        );
    }
    drop(sim);
    let sim = reopen(&dir.db())?;
    assert_eq!(check(&sim, open(1)), Err(Reason::Declined));
    assert_eq!(sim.world.attention.revision(), before + 1);
    Ok(())
}

#[test]
fn partial_cancel_only_releases_unelapsed_time_once() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let req = ask(&sim, PERSON, open(60));
    let reserved = sim.attend(WORLD, req.clone())?;
    let cmd = Command::Cancel {
        task_ref: reserved.event_refs[0],
    };
    sim.run_until(SimTime(437))?;
    assert_eq!(send(&mut sim, GUEST, cmd)?.reason, Reason::NotActive);
    let cancel = ask(&sim, PERSON, cmd);
    let result = sim.attend(WORLD, cancel.clone())?;
    assert_eq!(result.released_minutes, 43);
    assert_eq!(
        sim.world.attention.reserved_today(PERSON, sim.world.now),
        17
    );
    drop(sim);
    let mut sim = reopen(&dir.db())?;
    for original in [cancel, req] {
        let repeat = sim.attend(WORLD, original)?;
        assert_eq!(
            (repeat.reason, repeat.cost_minutes, repeat.released_minutes),
            (Reason::Replayed, 0, 0)
        );
    }
    assert_eq!(send(&mut sim, PERSON, cmd)?.reason, Reason::NotActive);
    assert_eq!(check(&sim, open(44)), Err(Reason::DailyLimit));
    assert!(send(&mut sim, PERSON, open(43))?.accepted);
    Ok(())
}

#[test]
fn stale_handle_clock_fork_and_changed_payload_fail_closed() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let mut stale = reopen(&dir.db())?;
    let req = ask(&sim, PERSON, open(10));
    sim.run_until(SimTime(421))?;
    assert_eq!(sim.attend(WORLD, req.clone())?.reason, Reason::Stale);
    assert_eq!(stale.attend(WORLD, req)?.reason, Reason::Stale);
    let mut req = ask(&sim, PERSON, open(10));
    let branch = dir.0.join("same-seed.sqlite");
    sim.fork(&branch, None)?;
    let mut fork = reopen(&branch)?;
    assert_eq!(fork.attend("copy", req.clone())?.reason, Reason::WrongWorld);
    assert!(sim.attend(WORLD, req.clone())?.accepted);
    req.command = open(11);
    assert_eq!(sim.attend(WORLD, req)?.reason, Reason::RequestConflict);
    assert_eq!(
        fork.world.attention.reserved_today(PERSON, fork.world.now),
        0
    );
    Ok(())
}

#[test]
fn sqlite_abort_and_lost_reply_are_safe() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let req = ask(&sim, PERSON, open(20));
    let sql = Connection::open(dir.db())?;
    sql.execute_batch("CREATE TRIGGER stop95 BEFORE INSERT ON events WHEN NEW.kind='attention' BEGIN SELECT RAISE(ABORT,'test rollback'); END;")?;
    assert!(sim.attend(WORLD, req.clone()).is_err());
    assert_eq!(sim.world.attention.revision(), req.expected_revision);
    assert_eq!(sim.world.attention.reserved_today(PERSON, sim.world.now), 0);
    sql.execute_batch("DROP TRIGGER stop95;")?;
    drop(sql);
    let saved = sim.attend(WORLD, req.clone())?;
    drop(sim);
    let mut sim = reopen(&dir.db())?;
    let replay = sim.attend(WORLD, req)?;
    assert_eq!(saved.event_refs, replay.event_refs);
    assert_eq!((saved.cost_minutes, replay.cost_minutes), (20, 0));
    assert_eq!(
        sim.world.attention.reserved_today(PERSON, sim.world.now),
        20
    );
    Ok(())
}

#[test]
fn malformed_timestamp_rejected_at_both_open_paths() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let seq = send(&mut sim, PERSON, open(10))?.revision;
    drop(sim);
    let sql = Connection::open(dir.db())?;
    assert_eq!(
        sql.execute("UPDATE events SET t=t-1 WHERE seq=?1", [seq])?,
        1
    );
    drop(sql);
    assert!(reopen(&dir.db()).is_err());
    assert!(Sim::open(&dir.db(), pack()?, brain()).is_err());
    Ok(())
}

#[test]
fn scheduled_and_online_actions_guard_each_other() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let relax = Primitive::SpendTime {
        activity: Activity::Relax,
        minutes: 15,
    };
    assert!(sim.act_now(PERSON, "перерыв", vec![relax.clone()], sim.world.now)?[0].ok);
    drop(sim);
    let mut sim = reopen(&dir.db())?;
    assert_eq!(check(&sim, open(1)), Err(Reason::Busy));
    sim.run_until(SimTime(435))?;
    assert!(send(&mut sim, PERSON, open(10))?.accepted);
    let refused = sim.act_now(PERSON, "перерыв", vec![relax.clone()], sim.world.now)?;
    assert!(!refused[0].ok && refused[0].effects.is_empty() && refused[0].minutes == 0);
    sim.run_until(SimTime(445))?;
    assert!(sim.act_now(PERSON, "перерыв", vec![relax], sim.world.now)?[0].ok);
    Ok(())
}

#[test]
fn active_study_is_protected() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let me = sim.world.residents.get_mut(&PERSON).unwrap();
    me.occupation = Some(Occupation {
        field: "test".into(),
        schedule: WorkSchedule::PartTime,
    });
    me.studying = Some(aiworld_core::model::Study {
        program: "test".into(),
        level: 1,
        months_left: 1,
        tuition_month_minor: 1,
        skill_bonus: 1.0,
    });
    assert_eq!(check_at(&mut sim, 779, open(1)), Err(Reason::Shift));
    assert_eq!(check_at(&mut sim, 780, open(1)), Err(Reason::Study));
    assert_eq!(check_at(&mut sim, 929, open(1)), Err(Reason::Study));
    assert!(check_at(&mut sim, 930, open(1)).is_ok());
    Ok(())
}

#[test]
fn immediately_honor_refusal_owner_revocation_and_connection_loss() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let before = sim.world.digest();
    assert!(send(&mut sim, PERSON, open(60))?.accepted);
    assert_ne!(
        sim.world.digest(),
        before,
        "reservation was invisible to state digest"
    );
    sim.run_until(SimTime(425))?;
    let stopped = send(&mut sim, PERSON, consent(false))?;
    assert!(stopped.accepted && stopped.released_minutes == 55);
    assert_eq!(check(&sim, open(1)), Err(Reason::Declined));
    assert!(send(&mut sim, PERSON, share(Device::Phone, true))?.accepted);
    assert!(send(&mut sim, GUEST, open(50))?.accepted);
    sim.run_until(SimTime(428))?;
    let revoked = send(&mut sim, PERSON, share(Device::Phone, false))?;
    assert!(revoked.accepted && revoked.released_minutes == 0); // no leak of guest minutes
    assert_eq!(sim.world.attention.reserved_today(GUEST, sim.world.now), 3);
    assert_eq!(send(&mut sim, GUEST, open(1))?.reason, Reason::NoAccess);
    assert!(send(&mut sim, PERSON, consent(true))?.accepted);
    assert!(send(&mut sim, PERSON, usage(7, PHONE, Use::Call, 45))?.accepted);
    sim.run_until(SimTime(431))?;
    let weak = Command::Link {
        device: Device::Phone,
        signal: Signal::Weak,
        duration_minutes: 20,
    };
    assert_eq!(send(&mut sim, PERSON, weak)?.released_minutes, 42);
    assert!(send(&mut sim, PERSON, open(15))?.accepted);
    assert_eq!(send(&mut sim, PERSON, weak)?.released_minutes, 0);
    assert!(sim.world.attention.occupied(PERSON, sim.world.now));
    sim.run_until(SimTime(433))?;
    let lost = Command::Link {
        device: Device::Phone,
        signal: Signal::Offline,
        duration_minutes: 15,
    };
    assert_eq!(send(&mut sim, PERSON, lost)?.released_minutes, 13);
    drop(sim);
    let sim = reopen(&dir.db())?;
    assert_eq!(
        sim.world.attention.reserved_today(PERSON, sim.world.now),
        10
    );
    assert_eq!(sim.world.attention.reserved_today(GUEST, sim.world.now), 3);
    assert_eq!(check(&sim, open(1)), Err(Reason::Offline));
    Ok(())
}

#[test]
fn inconsistent_subject_cannot_open_as_another_residents_action() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let seq = send(&mut sim, PERSON, open(10))?.revision;
    drop(sim);
    let sql = Connection::open(dir.db())?;
    assert_eq!(
        sql.execute("UPDATE events SET subject=2 WHERE seq=?1", [seq])?,
        1
    );
    drop(sql);
    assert!(reopen(&dir.db()).is_err());
    Ok(())
}

#[test]
fn a_backdated_legacy_action_must_not_cover_a_reserved_slot() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    assert!(send(&mut sim, PERSON, open(10))?.accepted);
    let earlier = sim.world.now.plus_minutes(-1);
    let relax = Primitive::SpendTime {
        activity: Activity::Relax,
        minutes: 15,
    };
    let result = sim.act_now(PERSON, "раньше", vec![relax], earlier);
    assert!(result.is_err() || !result.unwrap()[0].ok);
    Ok(())
}

#[test]
fn five_short_opens_fit_one_hour_but_a_sixth_does_not() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    for i in 0..5 {
        sim.run_until(SimTime(420 + i * 12))?;
        let endpoint = if i % 2 == 0 { PHONE } else { PC };
        let req = ask(&sim, PERSON, usage((i + 1) as u64, endpoint, Use::Open, 12));
        let before = sim.world.attention.revision();
        for _ in 0..5 {
            assert_eq!(sim.world.attention_check(WORLD, &req), Ok(()));
        }
        assert_eq!(
            sim.world.attention.revision(),
            before,
            "preview must not spend or log"
        );
        assert_eq!(sim.attend(WORLD, req)?.cost_minutes, 12);
        if i == 2 {
            drop(sim);
            sim = reopen(&dir.db())?;
        }
    }
    sim.run_until(SimTime(480))?;
    assert_eq!(
        sim.world.attention.reserved_today(PERSON, sim.world.now),
        60
    );
    assert_eq!(
        send(&mut sim, PERSON, usage(6, PHONE, Use::Browse, 1))?.reason,
        Reason::DailyLimit
    );
    assert!(send(&mut sim, PERSON, usage(6, PHONE, Use::Delivery, 0))?.accepted);
    Ok(())
}

#[test]
fn daily_cap_cannot_turn_sleep_or_a_shift_into_free_time() -> Result<()> {
    let dir = Temp::new();
    let mut sim = fixture(&dir)?;
    let me = sim.world.residents.get_mut(&PERSON).unwrap();
    me.studying = None;
    me.occupation = Some(Occupation {
        field: "test".into(),
        schedule: WorkSchedule::FullTime,
    });
    assert!(
        send(
            &mut sim,
            PERSON,
            Command::Preference {
                willing: true,
                daily_minutes: 960
            }
        )?
        .accepted
    );
    let mut moments = [0; 3];
    for t in 0..1440 {
        let bucket = match check_at(&mut sim, t, open(1)) {
            Err(Reason::Asleep) => 0,
            Err(Reason::Shift) => 1,
            Ok(()) => 2,
            other => panic!("{t}: {other:?}"),
        };
        moments[bucket] += 1;
    }
    assert_eq!(moments, [480, 480, 480]);
    assert_eq!(sim.world.attention.reserved_today(PERSON, sim.world.now), 0);
    Ok(())
}

#[test]
fn pending_studio_must_not_accept_events_which_prevent_launch() -> Result<()> {
    let dir = Temp::new();
    let mut sim = Sim::create_studio(&dir.db(), pack()?, 95003, 3, brain())?;
    sim.store.meta_set("studio", "pending")?;
    let rev = sim.world.attention.revision();
    let reply = send(&mut sim, PERSON, consent(true))?;
    assert_eq!(reply.reason, Reason::Unavailable);
    assert_eq!(sim.world.attention.revision(), rev);
    assert!(sim.studio_open());
    Ok(())
}

#[test]
fn first_launch_after_replacing_studio_roster_is_not_stale() -> Result<()> {
    let dir = Temp::new();
    let mut sim = Sim::create_studio(&dir.db(), pack()?, 95003, 3, brain())?;
    sim.store.meta_set("studio", "pending")?;
    sim.cast_batch(
        aiworld_core::casting::CastBrief::Realistic,
        None,
        true,
        |_, _, _| {},
    )?;
    let roster: Vec<_> = sim
        .world
        .residents
        .values()
        .map(|r| aiworld_core::studio::Founder::from_resident(r, sim.world.now))
        .take(2)
        .collect();
    let revision = format!("{:016x}", sim.world.digest());
    sim.start_cast(roster, &revision)?;
    assert_eq!(
        sim.world.attention.revision() as usize,
        sim.store.load_events()?.len()
    );
    let req = ask(&sim, PERSON, consent(true));
    let admitted = sim.attend(WORLD, req.clone())?;
    assert!(admitted.accepted);
    drop(sim);
    let mut sim = reopen(&dir.db())?;
    assert_eq!(sim.attend(WORLD, req)?.reason, Reason::Replayed);
    assert_eq!(sim.world.residents.len(), 2);
    Ok(())
}
