//! Temporary composition only; install in the separately pinned #95 worktree.
use aiworld_core::{
    attention::{Command, Device, Endpoint, Intent, Reason, Use},
    choice::{Limits, Mode, Outcome, Target, decide},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive, Tier},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;
const KEY: &str = "choice172-joint-95";
fn ask(s: &Sim, cmd: Command) -> Intent {
    Intent {
        expected_revision: s.world.attention.revision(),
        expected_minute: s.world.now.0,
        world_id: KEY.into(),
        actor: 1,
        command: cmd,
        request_id: format!("choice172:{}", s.world.attention.revision()),
    }
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn main() -> Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    ensure!(args.len() == 2);
    let db = Path::new(&args[1]);
    ensure!(!db.exists());
    let p = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mut s = Sim::create(db, p, 2001, 5, brain())?;
    s.god(
        vec![1, 2, 3],
        vec![GodOp::SetAge { years: 31 }, GodOp::SetCash { uah: 200000. }],
        "№172 fixture",
    )?;
    let start = s.world.now;
    for k in ["smartphone", "mobile_plan_month"] {
        let now = s.world.now;
        let a = s.act_now(
            1,
            "provision",
            vec![Primitive::Buy {
                category: k.into(),
                tier: Tier::Budget,
                seller: None,
            }],
            now,
        )?;
        ensure!(a[0].ok);
        s.run_until(now.plus_minutes(a[0].minutes))?;
    }
    s.run_until(start.plus_minutes(19 * 60))?;
    let t = s.world.now;
    ensure!(
        s.act_now(
            2,
            "Контроль",
            vec![Primitive::Message {
                to: 1,
                text: "Как прошёл день?".into()
            }],
            t
        )?[0]
            .ok
    );
    ensure!(
        s.act_now(
            3,
            "Контроль",
            vec![Primitive::Post {
                text: "Открытая мастерская".into(),
                topic: "work".into()
            }],
            t
        )?[0]
            .ok
    );
    let d = decide(&s.world, &s.store, 1, t, Mode::Rules, Limits::default())?;
    let Outcome::Use(target) = d.outcome else {
        anyhow::bail!("no candidate: {d:?}")
    };
    let cmd = Command::Use {
        app_id: match target {
            Target::Reply(_) => 6,
            Target::Follow(_) => 1,
            Target::Join(_) => 7,
        },
        endpoint: Endpoint {
            owner: 1,
            device: Device::Phone,
        },
        activity: Use::Open,
        duration_minutes: d.minutes as u16,
    };
    let req = ask(&s, cmd);
    ensure!(s.world.attention_check(KEY, &req) == Err(Reason::Declined));
    let consent = ask(
        &s,
        Command::Preference {
            willing: true,
            daily_minutes: 60,
        },
    );
    ensure!(s.attend(KEY, consent)?.accepted);
    let allowed = ask(&s, cmd);
    s.world
        .attention_check(KEY, &allowed)
        .map_err(|e| anyhow::anyhow!("{e:?}"))?;
    let before = target.seen(&s.world, 1);
    let accepted = s.attend(KEY, allowed.clone())?;
    ensure!(
        !before
            && accepted.reason == Reason::Reserved
            && accepted.cost_minutes == d.minutes as u16
            && !target.seen(&s.world, 1)
    );
    let p = s.pack;
    drop(s.store);
    let mut s = Sim::open_saved(db, p, brain())?;
    let retried = s.attend(KEY, allowed)?;
    ensure!(
        retried.reason == Reason::Replayed
            && retried.cost_minutes == 0
            && !target.seen(&s.world, 1)
    );
    println!(
        "{}",
        serde_json::json!({"advice":target,"declined_without_consent":true,"reserved":accepted,"replayed":retried,"application_effect":false,"atomic_joint_commit":"not implemented; do not execute a second transaction"})
    );
    Ok(())
}
