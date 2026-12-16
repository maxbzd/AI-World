//! New, disposable worlds only. Explicitly staged setups, not resident behavior.
use aiworld_core::{
    attention::{Command as Use, Intent, Reason},
    inbox::{
        Scope, Topic, Viewer,
        resident::{choose, current, offer, source},
    },
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, Tier},
    pack::Pack,
    sim::Sim,
    social::{accounts as a, boundaries as b},
    time::SimTime,
};
use anyhow::Result;
use b::{Command as C, Target as T};
use serde_json::json;
use std::{path::Path, time::Instant};
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn configure(s: &mut Sim, key: &str) -> Result<()> {
    s.configure_social(Some(key))?;
    s.reactions83 = true;
    s.boundaries89 = true;
    Ok(())
}
fn reopen(s: Sim, path: &Path, key: &str) -> Result<Sim> {
    let digest = s.world.digest();
    drop(s);
    let mut s = Sim::open_saved(path, pack()?, brain())?;
    configure(&mut s, key)?;
    assert_eq!(digest, s.world.digest());
    s.world.audit_social()?;
    Ok(s)
}
fn rev(s: &Sim) -> u64 {
    let n = s.world.social_view(a::Viewer::Observer).unwrap().revision();
    assert_eq!(n as i64, s.world.attention.revision());
    n
}
fn user(key: &str, person: u32) -> Scope<'_> {
    Scope {
        world_id: key,
        viewer: Viewer::Resident {
            resident: person,
            app: 7,
            account: 10000 + u64::from(person),
        },
    }
}
fn register(s: &mut Sim, key: &str, person: u32) -> Result<()> {
    let r = a::Request {
        world_id: key.into(),
        expected_revision: rev(s),
        request_id: format!("new:{person}"),
        actor_account_id: None,
        target_kind: a::Target::Account,
        target_id: 10000 + u64::from(person),
        command: a::Command::CreateAccount {
            app_id: 7,
            owner_kind: a::Owner::Resident,
            owner_id: person,
            details: a::Details {
                handle: format!("inbox_{person}"),
                display_name: format!("Житель {person}"),
                bio: String::new(),
                visibility: a::Visibility::Public,
                disclose_owner: false,
            },
        },
    };
    let receipt = s.social_change(person, r)?;
    assert!(receipt.accepted, "registration {person}: {receipt:?}");
    Ok(())
}
fn action(s: &mut Sim, key: &str, person: u32, t: T, id: u64, command: C) -> Result<u64> {
    let req = b::Request {
        world_id: key.into(),
        expected_revision: rev(s),
        request_id: format!("in:{}", rev(s)),
        target_kind: t,
        target_id: id,
        actor_account_id: 10000 + u64::from(person),
        command,
    };
    let receipt = s.boundary_change(person, req)?;
    assert!(receipt.accepted, "{receipt:?}");
    assert_eq!((receipt.cost_minutes, receipt.amount_minor), (0, 0));
    Ok(rev(s))
}
fn room(s: &mut Sim, key: &str, person: u32, c: C) -> Result<u64> {
    action(s, key, person, T::Group, 700, c)
}
fn post(s: &mut Sim, key: &str) -> Result<u32> {
    let id = s.world.next_post_id();
    action(
        s,
        key,
        1,
        T::Post,
        id.into(),
        C::PublishGroup {
            group_id: 700,
            room_id: None,
            text: Some("PRIVATE-122".into()),
            origin: None,
        },
    )?;
    Ok(id)
}

fn invites(s: Sim, path: &Path, key: &str, seed: u64) -> Result<()> {
    let mut s = s;
    for person in 1..=4 {
        register(&mut s, key, person)?;
    }
    let who = user(key, 3);
    s.god(
        vec![3],
        vec![
            GodOp::SetAge { years: 30 },
            GodOp::SetCash { uah: 200000.0 },
        ],
        "Контроль №122",
    )?;
    let mut setup_minutes = 0;
    let mut setup_cost = 0;
    for (sku, tier) in [
        ("smartphone", Tier::Budget),
        ("mobile_plan_month", Tier::Standard),
    ] {
        let t = s.world.now;
        let resolved = s.act_now(
            3,
            sku,
            vec![Primitive::Buy {
                category: sku.into(),
                tier,
                seller: None,
            }],
            t,
        )?;
        assert!(resolved[0].ok);
        setup_minutes += resolved[0].minutes;
        setup_cost -= resolved[0].cash_delta_for(3);
        s.run_until(t.plus_minutes(resolved[0].minutes))?;
    }
    let consent = Intent {
        world_id: key.into(),
        actor: 3,
        request_id: "consent3".into(),
        expected_minute: s.world.now.0,
        expected_revision: rev(&s) as i64,
        command: Use::Preference {
            willing: true,
            daily_minutes: 1,
        },
    };
    assert!(s.attend(key, consent)?.accepted);
    room(&mut s, key, 1, C::CreateGroup {})?;
    for person in 2..=4 {
        let id = 10000 + u64::from(person);
        action(
            &mut s,
            key,
            person,
            T::Account,
            id,
            C::Notifications { enabled: true },
        )?;
        room(&mut s, key, 1, C::Invite { account_id: id })?;
        assert_eq!(current(&s, user(key, person))?.len(), 1);
    }
    let ticket = current(&s, who)?[0].sources[0].ticket;
    assert!(source(&s, who, ticket)?.is_none());
    assert!(current(&s, user("wrong", 3))?.is_empty());
    assert!(
        current(
            &s,
            Scope {
                world_id: key,
                viewer: Viewer::Observer
            }
        )?
        .is_empty()
    );
    assert!(
        current(
            &s,
            Scope {
                world_id: key,
                viewer: Viewer::Resident {
                    resident: 4,
                    account: 10003,
                    app: 7
                }
            }
        )?
        .is_empty()
    );
    assert!(
        current(
            &s,
            Scope {
                world_id: key,
                viewer: Viewer::Resident {
                    resident: 3,
                    account: 10003,
                    app: 1
                }
            }
        )?
        .is_empty()
    );
    assert!(s.world.now.minute_of_day() < 420);
    let night = rev(&s);
    for _ in 0..5 {
        assert!(offer(&s, who, 0, 0)?.is_none());
    }
    assert_eq!(night, rev(&s));
    let decline = room(&mut s, key, 2, C::Decline {})?;
    let revoke = room(&mut s, key, 1, C::Remove { account_id: 10004 })?;
    let at = s.world.now.0 - s.world.now.minute_of_day() + 435;
    action(
        &mut s,
        key,
        3,
        T::Notice,
        ticket,
        C::Snooze { until_minute: at },
    )?;
    let mut s = reopen(s, path, key)?;
    for person in 2..=4 {
        assert!(current(&s, user(key, person))?.is_empty());
    }
    s.run_until(SimTime(at))?;
    assert_eq!(current(&s, who)?[0].sources[0].ticket, ticket);
    assert!(offer(&s, who, 405, 480)?.is_none());
    let (id, chosen) = offer(&s, who, 1380, 420)?.expect("free morning");
    assert_eq!(id, ticket);
    let wallet = s.world.residents[&3].cash_minor;
    let before = rev(&s);
    for _ in 0..5 {
        assert_eq!(offer(&s, who, 1380, 420)?, Some((id, chosen.clone())));
    }
    assert_eq!(rev(&s), before);
    assert!(choose(&mut s, who, 405, 480, id, &chosen)?.is_none());
    assert!(choose(&mut s, who, 1380, 420, id + 1, &chosen)?.is_none());
    let mut forged = chosen.clone();
    forged.actor = 4;
    assert!(choose(&mut s, who, 1380, 420, id, &forged)?.is_none());
    assert_eq!(rev(&s), before);
    let reservation = choose(&mut s, who, 1380, 420, id, &chosen)?.expect("explicit approval");
    assert!(reservation.accepted);
    let mut s = reopen(s, path, key)?;
    for _ in 0..4 {
        let replay = s.attend(key, chosen.clone())?;
        assert_eq!(replay.reason, Reason::Replayed);
        assert_eq!(replay.event_refs, reservation.event_refs);
    }
    assert_eq!(rev(&s), before + 1);
    assert_eq!(s.world.residents[&3].cash_minor, wallet);
    assert_eq!(s.world.attention.reserved_today(3, s.world.now), 1);
    s.run_until(s.world.now.plus_minutes(1))?;
    assert!(offer(&s, who, 1380, 420)?.is_none());
    let accepted = room(&mut s, key, 3, C::Accept {})?;
    assert!(current(&s, who)?.is_empty());
    let id = post(&mut s, key)?;
    let mention = action(
        &mut s,
        key,
        1,
        T::Post,
        id.into(),
        C::Mention { account_id: 10003 },
    )?;
    assert_eq!(current(&s, who)?[0].key.topic, Topic::Thread(id));
    assert!(!serde_json::to_string(&current(&s, who)?)?.contains("PRIVATE"));
    assert_eq!(source(&s, who, mention)?.unwrap().text, "PRIVATE-122");
    assert!(source(&s, user(key, 4), mention)?.is_none());
    let mut stale = Sim::open_saved(path, pack()?, brain())?;
    configure(&mut stale, key)?;
    assert!(source(&stale, who, mention)?.is_some());
    let removed = room(&mut s, key, 1, C::Remove { account_id: 10003 })?;
    assert!(source(&stale, who, mention).is_err());
    drop(stale);
    assert!(current(&s, who)?.is_empty());
    let s = reopen(s, path, key)?;
    assert!(source(&s, who, mention)?.is_none());
    for person in 2..=4 {
        assert!(current(&s, user(key, person))?.is_empty());
    }
    println!(
        "{}",
        json!({"mode":"invite","world":key,"seed":seed,"setup_minutes":setup_minutes,
        "setup_cost_minor":setup_cost,"night_offers":0,"snoozed_ticket":ticket,"decline":decline,"revoke":revoke,
        "at":at,"open_seq":reservation.event_refs,"requests":5,"reserved":1,"accepted":accepted,
        "source_post":id,"mention":mention,"removed":removed,"after_restart":0,"digest":format!("{:016x}",s.world.digest())})
    );
    Ok(())
}

fn storm(mut s: Sim, path: &Path, key: &str, seed: u64) -> Result<()> {
    // 1,000 distinct people explicitly mention the same member in one thread.
    for person in 1..=1001 {
        register(&mut s, key, person)?;
    }
    room(&mut s, key, 1, C::CreateGroup {})?;
    for person in 2..=1001 {
        room(
            &mut s,
            key,
            1,
            C::Invite {
                account_id: 10000 + u64::from(person),
            },
        )?;
        room(&mut s, key, person, C::Accept {})?;
    }
    action(
        &mut s,
        key,
        1,
        T::Account,
        10001,
        C::Notifications { enabled: true },
    )?;
    let id = post(&mut s, key)?;
    let start = rev(&s);
    for person in 2..=1001 {
        action(
            &mut s,
            key,
            person,
            T::Post,
            id.into(),
            C::Mention { account_id: 10001 },
        )?;
    }
    assert_eq!(rev(&s), start + 1000);
    let who = user(key, 1);
    let until = s.world.now.plus_days(30);
    s.run_until(until)?;
    let mut s = reopen(s, path, key)?;
    let before = rev(&s);
    let watch = Instant::now();
    for _ in 0..5 {
        let rows = current(&s, who)?;
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].count, 1000);
        assert_eq!(rows[0].sources.len(), 1);
        assert!(offer(&s, who, 1380, 420)?.is_none());
    }
    let us = watch.elapsed().as_micros();
    assert_eq!(rev(&s), before);
    room(&mut s, key, 1, C::Remove { account_id: 10002 })?;
    assert_eq!(current(&s, who)?[0].count, 999);
    action(
        &mut s,
        key,
        1,
        T::Account,
        10001,
        C::Notifications { enabled: false },
    )?;
    let s = reopen(s, path, key)?;
    assert!(current(&s, who)?.is_empty());
    println!(
        "{}",
        json!({"mode":"storm","seed":seed,"world":key,"day":30,"post":id,"first":start+1,
        "last":start+1000,"after_month":before,"five_us":us,"rows":1,"count":1000,
        "after_remove":999,"after_disable":0,"digest":format!("{:016x}",s.world.digest())})
    );
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let path = Path::new(&args[1]);
    assert!(!path.exists(), "new file required");
    let seed = args[2].parse()?;
    let key = format!("city122-{seed}");
    let large = args[3] == "storm";
    assert!(large || args[3] == "invite");
    let mut s = Sim::create(path, pack()?, seed, if large { 1001 } else { 24 }, brain())?;
    configure(&mut s, &key)?;
    if large {
        storm(s, path, &key, seed)
    } else {
        invites(s, path, &key, seed)
    }
}
