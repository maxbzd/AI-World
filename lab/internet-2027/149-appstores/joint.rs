//! Temporary only. Paid product #86; #97 keys; #149 delivers the client, not a second license.
//! #148 standalone action hand-off is an owner-driven path on a paused private save.
use aiworld_core::{
    adoption as a,
    appstores::{self as z, desk as d},
    catalog as k, composer as c,
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Work},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use std::path::Path;
const P: z::Product = z::Product {
    owner: 1,
    work: 149,
};
const ID: u64 = 1_000_149;
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(p: &Path) -> Result<Sim> {
    Sim::open_saved(p, pack()?, brain())
}
fn market(p: &Path, actor: a::Principal, op: a::Command) -> Result<a::Response> {
    let mut s = open(p)?;
    let req = s
        .world
        .market
        .request("joint149", &format!("u{}", s.world.market_seq), ID, op);
    let reply = a::Session { enabled: true }.send(&mut s, actor, req)?;
    ensure!(reply.accepted, "{:?}", reply);
    Ok(reply)
}
fn cmd(p: &Path, actor: u32, intent: z::Intent, approved_minor: i64) -> Result<serde_json::Value> {
    let v = d::view(p, &pack()?, P, Some(actor))?;
    let rev = v["revision"].as_i64().unwrap();
    d::act(
        p,
        &pack()?,
        actor,
        z::Request {
            product: P,
            actor,
            request_id: format!("x{rev}"),
            world_id: v["world_id"].as_str().unwrap().into(),
            snapshot: Some(v["snapshot"].as_str().unwrap().into()),
            now: v["now"].as_i64().unwrap(),
            revision: rev,
            approved_minor,
            intent,
        },
        true,
    )
}
fn compose(p: &Path, actor: u32, intent: c::Intent) -> Result<c::Reply> {
    let pack = pack()?;
    let own = c::Owner::open(p, &pack, actor, true)?;
    let desk = own.desk(0)?;
    let r = own.submit(c::Request {
        actor,
        intent,
        world_id: desk.world_id,
        request_id: format!("r{}", desk.revision),
        expected_revision: desk.revision,
        expected_minute: desk.now_minute,
    })?;
    ensure!(r.accepted, "{}", r.reason);
    Ok(r)
}
fn client_action(p: &Path, target: c::Target) -> Result<c::Reply> {
    cmd(p, 2, z::Intent::OpenClient {}, 0)?;
    compose(
        p,
        2,
        c::Intent::Run {
            target,
            route: "plan".into(),
        },
    )
}
fn month(s: &Sim) -> i64 {
    s.world.residents[&2].cash_minor
}
#[test]
fn paid_upstream_one_actor_two_frontends_and_recall() -> Result<()> {
    let root = std::env::temp_dir().join(format!("r6-joint149-{}", std::process::id()));
    std::fs::create_dir(&root)?;
    let p = &root.join("world.db");
    let mut s = Sim::create(
        p,
        pack()?,
        std::env::var("SEED149")
            .ok()
            .and_then(|v| v.parse().ok())
            .unwrap_or(149001),
        16,
        brain(),
    )?;
    s.run_until(SimTime(1335))?;
    let t = s.world.now;
    let cash = month(&s);
    s.store.append(
        t,
        &Event::Effects {
            id: 1,
            cause: "synthetic native app fixture".into(),
            effects: vec![(
                1,
                Delta::StartWork {
                    work: Work {
                        id: 149,
                        title: "Район".into(),
                        kind: "app".into(),
                        quality: 70.,
                        months_left: 0,
                        published: Some(t),
                        income_minor: 0,
                    },
                },
            )],
        },
    )?;
    drop(s);
    let s = open(p)?;
    let scope = k::Scope::current(&s, "joint149")?;
    assert_eq!(scope.mode(), k::Mode::Off);
    assert_eq!(
        scope.inspect(k::Language::Ru, Some("App Store"))?[0].eligibility,
        k::Eligibility::Disabled
    );
    s.store
        .meta_set("net97_catalog", r#"{"version":1,"mode":"modern"}"#)?;
    let scope = k::Scope::current(&s, "joint149")?;
    for (label, key) in [("App Store", "app_store"), ("Google Play", "google_play")] {
        let v = scope.inspect(k::Language::Uk, Some(label))?;
        assert_eq!(v.len(), 1);
        assert_eq!(v[0].service_key, key);
        assert_eq!(v[0].eligibility, k::Eligibility::Candidate);
    }
    drop(s);
    use a::{
        Command as M,
        Principal::{Publisher, Resident},
    };
    market(
        p,
        Publisher,
        M::List(a::Offer {
            name: "Район".into(),
            city: "kyiv".into(),
            founder: 1,
            work_id: 149,
            team: vec![a::Share {
                owner: a::Owner::Resident(1),
                bps: 10000,
            }],
            edition: a::Edition {
                price: a::Price::Subscription {
                    amount_minor: 12345,
                },
                minutes: 3,
                reserve_pct: 5,
                horizon_days: 5,
                note: "План".into(),
            },
        }),
    )?;
    market(p, Publisher, M::Support)?;
    assert!(cmd(p, 1, z::Intent::OpenShop { price_minor: 12345 }, 0).is_err());
    cmd(p, 1, z::Intent::OpenShop { price_minor: 0 }, 0)?;
    cmd(
        p,
        1,
        z::Intent::PublishNote {
            text: "Занятие в саду".into(),
        },
        0,
    )?;
    for v in 1..=2 {
        cmd(
            p,
            1,
            z::Intent::Release {
                version: v,
                build: z::Build {
                    orchard: true,
                    droid: true,
                    min_level: 1,
                    reminders: v == 2,
                },
            },
            0,
        )?;
        cmd(
            p,
            1,
            z::Intent::List {
                channel: z::Channel::AppStore,
                version: v,
            },
            0,
        )?;
    }
    market(p, Resident(2), M::Install)?;
    market(p, Resident(2), M::Register)?;
    assert!(cmd(p, 2, z::Intent::OpenWeb {}, 0).is_err());
    let paid = market(p, Resident(2), M::Subscribe)?;
    let pay_rev = paid.revision;
    market(p, Resident(2), M::Visit)?;
    let s = open(p)?;
    assert_eq!(month(&s), cash - 12345);
    assert_eq!(a::catalog(&s.world)[0].active_7d, 1);
    drop(s);
    let web = cmd(p, 2, z::Intent::OpenWeb {}, 0)?;
    cmd(
        p,
        2,
        z::Intent::Device {
            device: z::Device {
                os: z::Os::Orchard,
                level: 1,
            },
        },
        0,
    )?;
    let install = |v, allow| z::Intent::Install {
        channel: z::Channel::AppStore,
        version: v,
        allow_reminders: allow,
    };
    cmd(p, 2, install(1, false), 0)?;
    assert!(cmd(p, 2, install(2, false), 0).is_err());
    cmd(p, 2, install(2, true), 0)?;
    let client = cmd(p, 2, z::Intent::OpenClient {}, 0)?;
    assert_eq!(web["page"], client["page"]);
    assert_eq!(
        d::view(p, &pack()?, P, None)?["shop"]["known_unique_users"],
        1
    );
    let spec = c::Spec {
        name: "Клуб сада".into(),
        local_city: false,
        slots: vec![c::Slot {
            role: "member".into(),
            limit: 1,
            founder_only: false,
        }],
        routes: vec![c::Route {
            key: "plan".into(),
            for_role: "member".into(),
            needs: vec![c::Need {
                role: "member".into(),
                people: 1,
                units: 1,
            }],
            window: c::Window {
                weekdays: (0..7).collect(),
                from: 420,
                until: 1380,
            },
            output: c::Output::Plan {
                goal: "Подготовить сад".into(),
                next: "Собрать список".into(),
                days: 3,
            },
        }],
    };
    let target = compose(p, 1, c::Intent::Publish { spec, source: None })?
        .target
        .unwrap();
    compose(
        p,
        2,
        c::Intent::Pledge {
            target,
            role: "member".into(),
            units: 1,
        },
    )?;
    let action = client_action(p, target)?;
    assert_eq!(action.cost_minutes, 5);
    cmd(p, 1, z::Intent::Recall { version: 2 }, 0)?;
    assert!(client_action(p, target).is_err());
    assert_eq!(cmd(p, 2, z::Intent::OpenWeb {}, 0)?["page"], web["page"]);
    market(p, Publisher, M::Refund { payment: pay_rev })?;
    assert!(cmd(p, 2, z::Intent::OpenWeb {}, 0).is_err());
    market(
        p,
        Publisher,
        M::Transfer {
            team: vec![a::Share {
                owner: a::Owner::Resident(3),
                bps: 10000,
            }],
        },
    )?;
    assert!(
        cmd(
            p,
            1,
            z::Intent::PublishNote {
                text: "Нет прав прежнего издателя".into()
            },
            0
        )
        .is_err()
    );
    let after = open(p)?;
    assert_eq!(month(&after), cash);
    assert_eq!(a::catalog(&after.world)[0].active_7d, 1);
    println!(
        "86 payment revision={pay_rev}, cash {cash} -> {} -> {}; 97 app_store/google_play; 149 unique=1; 148 actual {} minutes; recall/refund gate closed",
        cash - 12345,
        month(&after),
        action.cost_minutes
    );
    drop(after);
    std::fs::remove_dir_all(root)?;
    Ok(())
}
