// Test only. See joint.py for how this is attached to a temporary checkout.
use aiworld_core::attention::{self as att, Device, Endpoint, Use};

fn slot(s: &mut Sim, person: u32, command: att::Command) -> att::Reply {
    let req = att::Intent {
        request_id: format!("slot-{}", s.world.attention.revision()),
        world_id: scope().world_id,
        actor: person,
        expected_revision: s.world.attention.revision(),
        expected_minute: s.world.now.0,
        command,
    };
    s.attend(&scope().world_id, req).unwrap()
}
fn video(s: &mut Sim, who: u32, minutes: u16, app_id: u64) -> att::Reply {
    slot(
        s,
        who,
        att::Command::Use {
            app_id,
            endpoint: Endpoint {
                owner: who,
                device: Device::Phone,
            },
            activity: Use::Video,
            duration_minutes: minutes,
        },
    )
}

#[test]
fn prepaid_interruption_and_archive() {
    let (db, mut s) = create(12684);
    let [host, v, later, other, ..] = roster(&s);
    let mut device_cost = 0;
    for id in [host, v, later, other] {
        s.god(
            vec![id],
            vec![
                GodOp::SetAge { years: 30 },
                GodOp::SetCash { uah: 200000.0 },
            ],
            "Контроль №95: синтетическая копия",
        )
        .unwrap();
        for (category, tier) in [
            ("smartphone", Tier::Budget),
            ("mobile_plan_month", Tier::Standard),
        ] {
            let a = s
                .act_now(
                    id,
                    category,
                    vec![Primitive::Buy {
                        category: category.into(),
                        tier,
                        seller: None,
                    }],
                    s.world.now,
                )
                .unwrap();
            assert!(a[0].ok, "{a:?}");
            device_cost -= a[0].cash_delta_for(id);
            advance(&mut s, a[0].minutes);
        }
        let r = slot(
            &mut s,
            id,
            att::Command::Preference {
                willing: true,
                daily_minutes: 20,
            },
        );
        assert!(r.accepted);
    }
    let setup = s.world.now.0;
    advance(&mut s, 1200 - setup);
    let start = s.world.now.0;
    let show = ask(&mut s, host, announce(start, None, true), Scheduled);
    let second = ask(&mut s, other, announce(start, None, true), Scheduled);
    ask(&mut s, host, Start { show }, NoAccess);
    let app = scope().app_id;
    assert!(video(&mut s, host, 10, app).accepted);
    let scene = ask(&mut s, host, Start { show }, OnAir);
    assert!(video(&mut s, other, 10, app).accepted);
    ask(&mut s, other, Start { show: second }, OnAir);
    assert!(video(&mut s, v, 1, 5).accepted);
    ask(&mut s, v, Watch { show, minutes: 1 }, NoAccess);
    let prior = s
        .world
        .attention
        .last_slot(v, s.world.now)
        .unwrap()
        .task_ref;
    assert!(slot(&mut s, v, att::Command::Cancel { task_ref: prior }).accepted);
    let r = video(&mut s, v, 9, app);
    assert_eq!(r.cost_minutes, 9);
    ask(&mut s, v, Watch { show, minutes: 10 }, NoAccess);
    let watch = request(&s, v, Watch { show, minutes: 9 });
    let confirmed = s.live_submit(&scope(), watch.clone()).unwrap();
    assert!(confirmed.accepted);
    assert_eq!(confirmed.cost_minutes, 0);
    assert_eq!(video(&mut s, v, 1, 5).reason, att::Reason::Busy);
    advance(&mut s, 1);
    ask(&mut s, v, Clip { show, scene }, Clipped);
    ask(
        &mut s,
        host,
        Chat {
            show,
            text: "Второй куплет".into(),
        },
        Posted,
    );
    s = reopen(&db, s);
    let retry = s.live_submit(&scope(), watch).unwrap();
    assert_eq!(retry.reason, Duplicate);
    assert_eq!(retry.cost_minutes, 0);
    advance(&mut s, 1);
    ask(
        &mut s,
        v,
        Chat {
            show,
            text: "Слышу!".into(),
        },
        Posted,
    );
    advance(&mut s, 1);
    ask(&mut s, v, Transfer { show, to: second }, Switched);
    advance(&mut s, 2);
    let lost = slot(
        &mut s,
        v,
        att::Command::Link {
            device: Device::Phone,
            signal: att::Signal::Offline,
            duration_minutes: 60,
        },
    );
    assert_eq!(lost.released_minutes, 4);
    ask(
        &mut s,
        v,
        Chat {
            show: second,
            text: "Нет сети".into(),
        },
        NoAccess,
    );
    assert_eq!(video(&mut s, v, 1, app).reason, att::Reason::Offline);
    advance(&mut s, 5);
    assert!(video(&mut s, later, 3, app).accepted);
    ask(&mut s, later, Replay { show, minutes: 3 }, Reserved);
    advance(&mut s, 3);
    let s = reopen(&db, s);
    let p = panel(&s);
    let used = s.world.attention.reserved_today(v, s.world.now);
    assert_eq!(used, 5);
    assert_eq!(card(&s, show)["audience"]["live_minutes"], 3);
    assert_eq!(card(&s, second)["audience"]["live_minutes"], 2);
    assert_eq!(card(&s, show)["audience"]["replay_minutes"], 3);
    println!(
        "JOINT126 {}",
        json!({"panel":p,"app_id":app,"setup":setup,"device_cost_minor":device_cost,"paid_minutes":used,"watcher":v,"source":show,"target":second})
    );
}
