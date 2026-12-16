use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

struct TestDb(PathBuf);
impl Drop for TestDb {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.0);
        let _ = std::fs::remove_dir(self.0.parent().unwrap());
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn setup() -> (TestDb, Sim) {
    static INDEX: AtomicU32 = AtomicU32::new(0);
    let dir = std::env::temp_dir().join(format!(
        "aiworld130-{}-{}.db",
        std::process::id(),
        INDEX.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&dir).unwrap();
    let db = TestDb(dir.join("world.db"));
    let s = Sim::create(&db.0, pack(), 130001, 24, brain()).unwrap();
    (db, s)
}
fn cmd(s: &Sim, id: u32, origin: Origin) -> Command {
    let seq = s.world.trends.revision();
    Command {
        request: Request {
            read_event: None,
            request_id: format!("r-{id}-{seq}"),
            world_id: "w130".into(),
            actor: id,
            origin,
            expected_revision: seq,
            expected_minute: s.world.now.0,
            channel: Channel {
                account_id: id as u64 + 100,
                app_id: 1,
                service_key: "x".into(),
            },
        },
        title: "Тема".into(),
        text: "Оригинальная запись".into(),
    }
}
fn access() -> Access<'static> {
    Access {
        active_world: "w130",
        can_show: &|_| true,
    }
}
fn host(c: &Command) -> Admission<'static> {
    Admission {
        view: access(),
        actor: c.request.actor,
        free_minutes: 90,
        read_minutes: if c.request.origin.parent().is_some() {
            2
        } else {
            0
        },
        approves: &|_| true,
    }
}
fn publish(s: &mut Sim, id: u32, origin: Origin) -> Reference {
    let c = cmd(s, id, origin);
    let out = s.publish_trend(&host(&c), c).unwrap();
    assert!(out.accepted, "{out:?}");
    out.target.unwrap()
}
fn reject(s: &mut Sim, h: &Admission<'_>, c: Command, reason: Reason) {
    let digest = s.world.digest();
    let rev = s.world.trends.revision();
    let out = s.publish_trend(h, c).unwrap();
    assert_eq!(out.reason, reason, "{out:?}");
    assert!(
        !out.accepted
            && out.cost_minutes == 0
            && out.amount_minor == 0
            && out.event_refs.is_empty()
            && out.target.is_none()
    );
    assert_eq!(s.world.digest(), digest);
    assert_eq!(s.world.trends.revision(), rev);
}

#[test]
fn rolling_windows_count_residents_and_require_a_true_peak() {
    let d = MIN_PER_DAY;
    let mut signals = [(2, 2), (1, 3), (3, 4), (d + 3, 2)];
    assert_eq!(pulse(d + 3, &mut signals), (3, 0, Phase::Saturated));
    assert_eq!(pulse(3 * d + 1, &mut signals), (2, 0, Phase::Quiet));
    assert_eq!(pulse(8 * d + 3, &mut signals), (0, 0, Phase::Faded));
    assert_eq!(
        pulse(18 * d, &mut [(0, 2), (4 * d, 3), (9 * d, 4)]),
        (0, 0, Phase::Quiet)
    );
    assert_eq!(
        pulse(3 * d, &mut [(0, 2), (d, 2), (2 * d, 2), (3 * d, 2)]),
        (1, 0, Phase::Quiet)
    );
    assert_eq!(pulse(1, &mut []), (0, 0, Phase::Quiet));
}

#[test]
fn no_ancestor_leak_or_hidden_contribution_after_revocation() {
    let (_db, mut s) = setup();
    let a = publish(&mut s, 1, Origin::Independent);
    let b = publish(&mut s, 2, Origin::Link { parent: a.clone() });
    let c = publish(&mut s, 3, Origin::Remix { parent: b.clone() });
    let hide = |r: &Reference| r.post_id != b.post_id;
    let restricted = Access {
        active_world: "w130",
        can_show: &hide,
    };
    assert_eq!(s.trend_view(&restricted, &c), Err(Reason::Denied));
    let old = s.trend_view(&restricted, &a).unwrap();
    assert_eq!((old.links, old.remixes, old.distinct_72h), (0, 0, 0));
    let d = cmd(&s, 4, Origin::Link { parent: c });
    reject(
        &mut s,
        &Admission {
            view: restricted,
            ..host(&d)
        },
        d,
        Reason::Denied,
    );
}
#[test]
fn actor_clock_identity_parent_version_world_and_copy_are_bound() {
    let (_db, mut s) = setup();
    let stale = cmd(&s, 4, Origin::Independent);
    let a = publish(&mut s, 1, Origin::Independent);
    reject(&mut s, &host(&stale), stale, Reason::Stale);
    let mut c = cmd(&s, 2, Origin::Independent);
    reject(
        &mut s,
        &Admission {
            actor: 1,
            ..host(&c)
        },
        c.clone(),
        Reason::Denied,
    );
    reject(
        &mut s,
        &Admission {
            view: Access {
                active_world: "w131",
                ..access()
            },
            ..host(&c)
        },
        c.clone(),
        Reason::Denied,
    );
    c.request.channel.account_id = a.channel.account_id;
    reject(&mut s, &host(&c), c.clone(), Reason::Conflict);
    c.request.channel.account_id = 0;
    reject(&mut s, &host(&c), c.clone(), Reason::Invalid);
    c.request.expected_minute += 1;
    reject(&mut s, &host(&c), c, Reason::Stale);
    for mutate in 0..8 {
        let mut wrong = a.clone();
        match mutate {
            0 => wrong.post_id += 1,
            1 => wrong.author = 2,
            2 => wrong.world_id = "w131".into(),
            3 => wrong.source_seq += 1,
            4 => wrong.at_minute += 1,
            5 => wrong.version += 1,
            6 => wrong.channel.app_id += 1,
            _ => wrong.channel.account_id += 1,
        }
        let c = cmd(&s, 2, Origin::Remix { parent: wrong });
        reject(&mut s, &host(&c), c, Reason::Denied);
    }
}
#[test]
fn request_retries_and_attention_across_services_survive_restart() {
    let (db, mut s) = setup();
    let c = cmd(&s, 1, Origin::Independent);
    let out = s.publish_trend(&host(&c), c.clone()).unwrap();
    assert!(out.accepted);
    let digest = s.world.digest();
    drop(s);
    let mut s = Sim::open_saved(&db.0, pack(), brain()).unwrap();
    assert_eq!(s.publish_trend(&host(&c), c.clone()).unwrap(), out);
    assert_eq!(s.world.digest(), digest);
    let mut changed = c;
    changed.text.push('!');
    reject(&mut s, &host(&changed), changed, Reason::Conflict);
    let mut second = cmd(&s, 1, Origin::Independent);
    second.request.channel = Channel {
        app_id: 2,
        account_id: 201,
        service_key: "threads".into(),
    };
    reject(&mut s, &host(&second), second, Reason::Busy);
}
#[test]
fn available_time_rechecked_and_veto_writes_nothing() {
    let (_db, mut s) = setup();
    let a = publish(&mut s, 1, Origin::Independent);
    let c = cmd(&s, 2, Origin::Link { parent: a });
    for read in [0, -1, 9] {
        reject(
            &mut s,
            &Admission {
                read_minutes: read,
                ..host(&c)
            },
            c.clone(),
            Reason::Invalid,
        );
    }
    reject(
        &mut s,
        &Admission {
            free_minutes: 17,
            ..host(&c)
        },
        c.clone(),
        Reason::Busy,
    );
    reject(
        &mut s,
        &Admission {
            approves: &|_| false,
            ..host(&c)
        },
        c.clone(),
        Reason::Denied,
    );
    let ok = s
        .publish_trend(
            &Admission {
                free_minutes: 18,
                ..host(&c)
            },
            c,
        )
        .unwrap();
    assert!(ok.accepted);
    assert_eq!(ok.cost_minutes, 18);
}

#[test]
fn failure_after_sql_insert_rolls_back_and_stale_writer_cannot_charge() {
    let (db, mut s) = setup();
    let mut stale = Sim::open_saved(&db.0, pack(), brain()).unwrap();
    let c = cmd(&s, 1, Origin::Independent);
    let prior = s.world.digest();
    assert!(
        s.publish_checked(&host(&c), c.clone(), |_| anyhow::bail!(
            "fault after insert"
        ))
        .is_err()
    );
    assert_eq!(s.world.digest(), prior);
    assert_eq!(
        Sim::open_saved(&db.0, pack(), brain())
            .unwrap()
            .world
            .digest(),
        prior
    );
    let yes = s.publish_trend(&host(&c), c).unwrap();
    assert!(yes.accepted);
    let conflict = cmd(&stale, 2, Origin::Independent);
    reject(&mut stale, &host(&conflict), conflict, Reason::Stale);
    assert_eq!(
        stale.trend_view(&access(), yes.target.as_ref().unwrap()),
        Err(Reason::Stale)
    );
}

#[test]
fn damaged_metadata_or_index_prevents_a_successful_replay() {
    for change in [
        "subject=2",
        "kind='unknown'",
        "payload=json_remove(payload,'$.actions[0].trend')",
        "payload=json_set(payload,'$.actions[0].minutes',1)",
        "payload=json_set(payload,'$.actions[0].trend.request.channel.account_id',1)",
    ] {
        let (db, mut s) = setup();
        let a = publish(&mut s, 1, Origin::Independent);
        s.store
            .trend_db()
            .execute(
                &format!("UPDATE events SET {change} WHERE seq=?1"),
                [a.source_seq],
            )
            .unwrap();
        drop(s);
        assert!(Sim::open_saved(&db.0, pack(), brain()).is_err(), "{change}");
        assert!(Sim::open(&db.0, pack(), brain()).is_err(), "{change}");
    }
}

#[test]
fn same_judge_effects_as_regular_post_but_no_inbox_is_needed() {
    let (_db, mut s) = setup();
    let c = cmd(&s, 1, Origin::Independent);
    let mut plain = s.world.clone();
    let brain = brain();
    let ordinary = crate::judge::Judge {
        pack: &s.pack,
        brain: &brain,
        store: &s.store,
    }
    .resolve(
        &plain,
        1,
        LABEL,
        &[Primitive::Post {
            text: c.text.clone(),
            topic: c.title.clone(),
        }],
        plain.now,
        &crate::mind::DecisionContext::default(),
    )
    .unwrap();
    plain.apply(
        plain.now,
        &Event::ActionResolved {
            id: 1,
            intent: LABEL.into(),
            actions: ordinary,
        },
    );
    s.publish_trend(&host(&c), c).unwrap();
    assert_eq!(
        serde_json::to_value(&plain.posts).unwrap(),
        serde_json::to_value(&s.world.posts).unwrap()
    );
    assert_eq!(
        serde_json::to_value(&plain.residents).unwrap(),
        serde_json::to_value(&s.world.residents).unwrap()
    );
}

#[test]
fn prior_read_must_be_this_actors_actual_completed_receipt() {
    let (_db, mut s) = setup();
    let a = publish(&mut s, 1, Origin::Independent);
    let unrelated = publish(&mut s, 3, Origin::Independent);
    let mut c = cmd(&s, 2, Origin::Remix { parent: a });
    c.request.read_event = Some(unrelated.source_seq);
    reject(&mut s, &host(&c), c.clone(), Reason::Invalid);
    reject(
        &mut s,
        &Admission {
            read_minutes: 0,
            ..host(&c)
        },
        c,
        Reason::Denied,
    );
}

#[test]
fn calendar_cannot_be_double_booked() {
    let (_db, mut s) = setup();
    let c = cmd(&s, 1, Origin::Independent);
    s.world.paths.entry(1).or_default().booking = Some(life::Booking {
        host: 1,
        guest: 2,
        when: s.world.now.plus_minutes(15),
        place: "Клуб".into(),
    });
    reject(&mut s, &host(&c), c, Reason::Busy);
}

#[test]
fn same_name_same_service_and_two_accounts_cannot_invent_a_wave() {
    let (_db, mut s) = setup();
    let original = publish(&mut s, 1, Origin::Independent);
    let other = publish(&mut s, 2, Origin::Independent);
    let change = publish(
        &mut s,
        3,
        Origin::Link {
            parent: original.clone(),
        },
    );
    let distinct = s.trend_view(&access(), &other).unwrap();
    assert_eq!(distinct.path.len(), 1);
    assert_eq!(distinct.distinct_72h, 0);
    let mut c = cmd(&s, 4, Origin::Remix { parent: change });
    c.request.channel.account_id += 100;
    c.request.channel.app_id = 2;
    reject(&mut s, &host(&c), c, Reason::Conflict);
    let mut denied = cmd(&s, 4, Origin::Independent);
    denied.request.world_id = "w131".into();
    reject(
        &mut s,
        &Admission {
            view: Access {
                active_world: "w131",
                ..access()
            },
            ..host(&denied)
        },
        denied,
        Reason::Denied,
    );
}

#[test]
fn draft_actors_cannot_publish_until_the_roster_is_committed() {
    let mut s = Sim::create_studio(Path::new(":memory:"), pack(), 130002, 4, brain()).unwrap();
    // Desktop marks the editable roster explicitly (app/src/worlds.rs).
    s.store.meta_set("studio", "pending").unwrap();
    assert!(s.studio_open());
    let c = cmd(&s, 1, Origin::Independent);
    reject(&mut s, &host(&c), c, Reason::Denied);
    let revision = format!("{:016x}", s.world.digest());
    let people = s
        .world
        .residents
        .values()
        .map(|r| crate::studio::Founder::from_resident(r, s.world.now))
        .collect();
    s.start_cast(people, &revision).unwrap();
    assert!(!s.studio_open());
    let original = publish(&mut s, 1, Origin::Independent);
    assert_eq!(
        original.source_seq,
        s.store.load_events().unwrap().len() as i64
    );
}
