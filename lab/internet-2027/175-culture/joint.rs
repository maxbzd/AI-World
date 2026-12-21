//! Temporary integration test for the exact pins in joint.py, not built on the feature branch.
use aiworld_core::{
    learning::{Op, game},
    life::Choice,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::GodOp,
    pack::Pack,
    sim::Sim,
    social::trends::{Access, Admission, Channel, Command, Origin, Request},
};
use anyhow::{Context, Result, ensure};
use std::path::{Path, PathBuf};
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
// Move only the normal simulation clock. Never clear a cooldown, booking or journal row.
fn wait_for_room(db: &Path, pack: &Path, actor: u32) -> Result<()> {
    let mut sim = Sim::open_saved(db, Pack::load(pack)?, brain())?;
    sim.culture_enabled = true;
    let begin = sim.world.now;
    for _ in 0..24 {
        let now = sim.world.now;
        let p = sim.world.paths.get(&actor);
        let mut next = now;
        if let Some(last) = p.and_then(|x| x.last_session) {
            next = next.max(last.plus_days(1));
        }
        if let Some(b) = p.and_then(|x| x.booking.as_ref())
            && b.when >= next && b.when < next.plus_minutes(240) {
                next = b.when.plus_minutes(240);
        }
        if next == now {
            println!("available resident {actor}: advanced {} native minutes", now.0 - begin.0);
            return Ok(());
        }
        sim.run_until(next)?;
    }
    anyhow::bail!("no eligible native slot in 24 transitions")
}
#[test]
fn one_world_no_permission_no_cultural_credit_and_private_practice_stays_private() -> Result<()> {
    let p = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
    let d = Temp(std::env::temp_dir().join(format!("culture175-joint-{}", std::process::id())));
    std::fs::create_dir(&d.0)?;
    let db = d.0.join("world.sqlite");
    let mut s = Sim::create(&db, Pack::load(&p)?, 175001, 16, brain())?;
    let start = s.world.now;
    s.god(
        vec![1, 2, 3, 4],
        vec![
            GodOp::MoveCity {
                city: "kyiv".into(),
                district: "podilskyi".into(),
            },
            GodOp::SetAge { years: 35 },
            GodOp::SetCash { uah: 4000. },
        ],
        "вымышленный контроль",
    )?;
    s.culture_enabled = true;
    let c = Choice {
        activity: "practice".into(),
        subject: "craft".into(),
        ..Default::default()
    };
    ensure!(s.act_now(1, "ремесло", vec![c.primitive()], start)?[0].ok);
    let form = s.world.culture.carriers[&1].2.clone();
    s.run_until(start.plus_days(1))?;
    let world = "w175";
    let req = Command {
        request: Request {
            world_id: world.into(),
            actor: 1,
            expected_revision: s.world.trends.revision(),
            expected_minute: s.world.now.0,
            request_id: "original175".into(),
            read_event: None,
            origin: Origin::Independent,
            channel: Channel {
                app_id: 1,
                account_id: 101,
                service_key: "x".into(),
            },
        },
        title: form.subject.clone(),
        text: form.register.phrase().into(),
    };
    let host = Admission {
        view: Access {
            active_world: world,
            can_show: &|_| true,
        },
        actor: 1,
        read_minutes: 0,
        free_minutes: 90,
        approves: &|_| true,
    };
    let r = s.publish_trend(&host, req)?;
    ensure!(r.accepted, "trend not accepted: {:?}", r.reason);
    let target = r.target.unwrap();
    let _visible = s.trend_view(&host.view, &target).map_err(|e| anyhow::anyhow!("visible record: {e:?}"))?;
    ensure!(
        s.trend_view(
            &Access {
                active_world: world,
                can_show: &|_| false
            },
            &target
        )
        .is_err()
    );
    ensure!(
        s.world.culture.view(4, s.world.now)["heard_not_enacted"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    drop(s);
    let key = game::enable(&db, &p)?.0;
    let act = |id, rq, op| {
        // Like the real №173 client, get the ticket, revision and minute in one status call.
        // The original activation token is a view handle, not the next mutation ticket.
        let (ticket, rev, t) = game::status(&db)?;
        let ticket = ticket.ok_or_else(|| anyhow::anyhow!("learning not active"))?;
        game::execute(&db, &p, &ticket, rev, t, id, rq, op).with_context(|| format!("{rq} resident {id} at {t}"))
    };
    let origin = act(
        3,
        "intro",
        Op::Introduce {
            learner: 2,
            sourced: true,
        },
    )?
    .seq;
    wait_for_room(&db, &p, 2)?;
    let course = act(
        2,
        "enroll",
        Op::Enroll {
            origin,
            peer: 3,
            sourced: true,
        },
    )?
    .seq;
    wait_for_room(&db, &p, 2)?;
    let q = act(
        2,
        "private-drill",
        Op::Apply {
            lesson: course,
            case: 4,
            seen: None,
        },
    )?;
    ensure!(q.minutes == 90 && q.attempt.is_some(), "no real private practice");
    let before_repeat = game::status(&db)?;
    let repeat = act(
        2,
        "private-drill",
        Op::Apply {
            lesson: course,
            case: 4,
            seen: None,
        },
    )?;
    ensure!(q.seq == repeat.seq);
    ensure!(before_repeat == game::status(&db)?, "duplicate advanced the journal");
    ensure!(game::view(&db, &p, &key, 4)?.is_empty());
    let s = Sim::open_saved(&db, Pack::load(&p)?, brain())?;
    ensure!(
        s.world.culture.view(2, s.world.now)["carrier"].is_null(),
        "private learning became a public cultural origin"
    );
    ensure!(
        s.world.culture.view(4, s.world.now)["heard_not_enacted"]
            .as_array()
            .unwrap()
            .is_empty()
    );
    println!(
        "130 public gated post #{}, hidden on revoke; 173 private attempt #{} repeat #{}; cultural root #{} with no automatic recipients",
        target.post_id, q.seq, repeat.seq, form.root
    );
    Ok(())
}
