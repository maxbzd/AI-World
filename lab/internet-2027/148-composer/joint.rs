//! Compiled only by stage.py. Real pinned #85, #102 and #104 input records.
//! Manual intervention on synthetic adults, never a release or a demand trial.
use aiworld_core::{
    builder as b,
    casting::CastBrief,
    composer as c, forms as f, founders as a,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Sex,
    pack::Pack,
    sim::{PersonSpec, Sim},
    time::SimTime,
    world::World,
};
use anyhow::Result;
use std::{
    fs,
    path::{Path, PathBuf},
};

const W: &str = "copy148";
struct Local;
impl c::Host for Local {
    fn permits(
        &self,
        w: &World,
        at: SimTime,
        p: &c::Pin,
        owner: u32,
        viewer: u32,
        pledge: Option<i64>,
    ) -> bool {
        let Some(v) = w.product_view(p.app_id, Some(viewer)) else {
            return false;
        };
        at == w.now
            && w.journal_revision as u64 == w.founders.revision()
            && a::world148(w, W)
            && v.card.version == p.app_version
            && v.card.status == a::Status::Live
            && v.card.owner_kind == "resident"
            && v.card.owner_id == owner
            && v.access.is_some_and(|x| x.member)
            && f::permits148(w, W, at, p, owner, viewer, pledge)
    }
}
fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(path: &Path) -> Result<Sim> {
    let mut s = Sim::open_saved(path, pack()?, brain())?;
    s.configure_founders(Some((W, a::Policy::Manual)))?;
    assert_eq!(s.world.journal_revision as u64, s.world.founders.revision());
    Ok(s)
}
fn product(s: &mut Sim, actor: u32, command: a::Command) -> Result<a::Receipt> {
    let n = s.world.founders.revision();
    let r = s.product_change(
        actor,
        a::Request {
            request_id: format!("a{n}"),
            world_id: W.into(),
            expected_revision: n,
            actor_account_id: None,
            target_kind: "app".into(),
            target_id: a::FIRST,
            command,
        },
    )?;
    assert!(r.accepted, "{r:?}");
    assert_eq!(r.revision as i64, s.world.journal_revision);
    Ok(r)
}
fn page(s: &mut Sim, target: Option<u64>, action: b::Action) -> Result<i64> {
    let n = s.world.journal_revision;
    let r = s.builder_command(
        b::Access::Enabled {
            world_id: W,
            actor: Some(1),
        },
        b::Request {
            request_id: format!("b{n}"),
            world_id: W.into(),
            actor: 1,
            expected_revision: n,
            expected_minute: s.world.now.0,
            target,
            action,
        },
    )?;
    assert!(r.accepted, "{r:?}");
    Ok(r.revision)
}
fn form(s: &mut Sim, actor: u32, intent: f::Intent) -> Result<i64> {
    let n = s.world.journal_revision;
    let r = s.forms_command(
        f::Access::Session {
            world_id: W,
            actor: Some(actor),
        },
        f::Command {
            request_id: format!("f{n}"),
            world_id: W.into(),
            actor,
            expected_revision: n,
            expected_minute: s.world.now.0,
            intent,
        },
    )?;
    assert!(r.accepted, "{r:?}");
    Ok(r.revision)
}
fn submit(o: &c::Owner<'_>, intent: c::Intent, reason: &str) -> Result<c::Reply> {
    let d = o.desk(0)?;
    let q = c::Request {
        actor: d.actor,
        request_id: format!("q{}", d.revision),
        world_id: d.world_id,
        expected_revision: d.revision,
        expected_minute: d.now_minute,
        intent,
    };
    let r = o.submit(q.clone())?;
    assert_eq!(r.reason, reason, "{q:?} {r:?}");
    if r.accepted {
        let again = o.submit(q)?;
        assert_eq!(again.reason, "Replayed");
        assert_eq!(again.event_refs, r.event_refs);
    } else {
        assert_eq!(d.revision, r.revision);
        assert!(r.event_refs.is_empty())
    }
    Ok(r)
}
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn product_to_current_page_to_application_to_real_action() -> Result<()> {
    use a::Command::*;
    let dir = std::env::temp_dir().join(format!("joint-148-{}", std::process::id()));
    fs::create_dir(&dir)?;
    let dir = Temp(dir);
    let db = dir.0.join("world.db");
    let seed = std::env::var("SEED148")
        .unwrap_or_else(|_| "148002".into())
        .parse()?;
    let mut s = Sim::create(&db, pack()?, seed, 0, brain())?;
    for id in 1..=4 {
        s.add_person(PersonSpec {
            name: format!("Персонаж {id}"),
            age: 28,
            sex: Sex::Female,
            district: None,
            profession: None,
            cash_uah: Some(2_000_000.),
            traits: None,
            real: false,
            brief: CastBrief::Realistic,
            about: "Тест".into(),
        })?;
    }
    s.configure_founders(Some((W, a::Policy::Manual)))?;
    let first = product(
        &mut s,
        1,
        Found(a::Spec {
            name: "Смена".into(),
            purpose: "Найти напарника".into(),
            rules: a::Rules {
                audience: a::Audience::Public,
                capabilities: [a::Feature::ShortText].into(),
                lifetime_minutes: None,
            },
            business_id: None,
        }),
    )?;
    product(&mut s, 2, Join)?;
    for day in 1..=2 {
        s.run_until(SimTime(day * 1440))?;
        product(&mut s, 1, Contribute)?;
    }
    let pilot = product(
        &mut s,
        2,
        Write {
            text: "Проверка связи".into(),
            parent_id: None,
        },
    )?;
    assert_eq!(
        s.world.product_view(a::FIRST, Some(2)).unwrap().card.status,
        a::Status::Prototype
    );
    s.run_until(SimTime(190 * 1440 + 1335))?;
    let release = product(&mut s, 1, Release)?;
    assert!(
        serde_json::from_str::<a::Command>(r#"{"kind":"run","payload":{"route":"now"}}"#).is_err()
    );
    let title = "Минуты вдвоём";
    let id = page(
        &mut s,
        None,
        b::Action::Create {
            site_id: None,
            route: "/pair".into(),
            content: b::Content {
                title: title.into(),
                blocks: vec![b::Block::Text {
                    text: "Заявка на занятие".into(),
                }],
            },
        },
    )? as u64;
    let publish = page(&mut s, Some(id), b::Action::Publish)?;
    let source = f::Target {
        world_id: W.into(),
        site_id: id,
        page_id: id,
        owner_id: 1,
        version: 1,
        published_seq: publish,
    };
    let seq = form(
        &mut s,
        1,
        f::Intent::Publish {
            previous: None,
            terms: f::Terms {
                title: title.into(),
                service: f::Service::Application {},
                unit_minor: 0,
                source: Some(source),
            },
        },
    )?;
    let form_id = seq as u64;
    let target = f::Target {
        world_id: W.into(),
        site_id: form_id,
        page_id: form_id,
        owner_id: 1,
        version: 1,
        published_seq: seq,
    };
    let apply = f::Intent::Submit {
        target: target.clone(),
        answer: f::Answer::Application {
            role: f::Role::Participant,
        },
        total_minor: 0,
    };
    drop(s);
    let pin = c::Pin {
        app_id: a::FIRST,
        app_version: 1,
        site_id: id,
        page_id: id,
        page_version: 1,
        published_seq: publish,
        form_id,
        form_version: 1,
    };
    let spec = c::Spec {
        name: title.into(),
        local_city: false,
        slots: vec![
            c::Slot {
                role: "host".into(),
                limit: 1,
                founder_only: true,
            },
            c::Slot {
                role: "partner".into(),
                limit: 1,
                founder_only: false,
            },
        ],
        routes: vec![c::Route {
            key: "now".into(),
            for_role: "partner".into(),
            needs: vec![
                c::Need {
                    role: "host".into(),
                    people: 1,
                    units: 1,
                },
                c::Need {
                    role: "partner".into(),
                    people: 1,
                    units: 1,
                },
            ],
            window: c::Window {
                weekdays: (0..7).collect(),
                from: 420,
                until: 1380,
            },
            output: c::Output::Language { code: "pt".into() },
        }],
    };
    let p = pack()?;
    let owner = |actor| c::Owner::with_host(&db, &p, actor, true, &Local);
    let mut wrong = pin.clone();
    wrong.published_seq -= 1;
    submit(
        &owner(1)?,
        c::Intent::Publish {
            spec: spec.clone(),
            source: Some(wrong),
        },
        "Unavailable",
    )?;
    let t = submit(
        &owner(1)?,
        c::Intent::Publish {
            spec,
            source: Some(pin),
        },
        "Applied",
    )?
    .target
    .unwrap();
    let step = c::Intent::Run {
        target: t,
        route: "now".into(),
    };
    assert!(owner(2)?.desk(0)?.cards.is_empty());
    let registration = form(&mut open(&db)?, 2, apply.clone())?;
    assert_eq!(owner(2)?.desk(0)?.cards.len(), 1);
    submit(
        &owner(2)?,
        c::Intent::Pledge {
            target: t,
            role: "partner".into(),
            units: 1,
        },
        "Applied",
    )?;
    submit(&owner(2)?, step.clone(), "MissingQuorum")?;
    submit(
        &owner(1)?,
        c::Intent::Pledge {
            target: t,
            role: "host".into(),
            units: 1,
        },
        "Applied",
    )?;
    form(
        &mut open(&db)?,
        2,
        f::Intent::Cancel {
            target: target.clone(),
            submission_id: registration,
        },
    )?;
    submit(&owner(2)?, step.clone(), "Unavailable")?;
    let renewal = form(&mut open(&db)?, 2, apply)?;
    submit(&owner(2)?, step.clone(), "RenewPledge")?;
    submit(&owner(2)?, c::Intent::Withdraw { target: t }, "Applied")?;
    submit(
        &owner(2)?,
        c::Intent::Pledge {
            target: t,
            role: "partner".into(),
            units: 1,
        },
        "Applied",
    )?;
    let before = owner(2)?.personal()?;
    let done = submit(&owner(2)?, step.clone(), "Applied")?;
    let after = owner(2)?.personal()?;
    assert_eq!(done.cost_minutes, 30);
    assert_eq!(after.cash_minor, before.cash_minor);
    let level = |v: &c::SelfView| v.languages.get("pt").copied().unwrap_or(0.);
    assert!(level(&after) > level(&before));
    submit(&owner(2)?, step.clone(), "AlreadyDone")?;
    let withdrawal = page(&mut open(&db)?, Some(id), b::Action::Withdraw)?;
    assert!(owner(2)?.desk(0)?.cards.is_empty());
    submit(&owner(2)?, step, "Unavailable")?;
    let restored = open(&db)?;
    assert_eq!(restored.world.residents[&2].languages["pt"], level(&after));
    println!(
        "{}",
        serde_json::json!({"seed":seed,"found":first,"pilot":pilot.revision,"released":release,
        "page":publish,"form":seq,"registration":registration,"renewal":renewal,"workflow":t,
        "receipt":done,"pt_before":level(&before),"pt_after":level(&after),"withdrawn":withdrawal,
        "reopened_revision":restored.world.journal_revision})
    );
    Ok(())
}
