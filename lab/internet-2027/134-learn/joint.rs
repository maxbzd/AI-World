// Lab-only coordinator for the exact attention and library pins. There is no
// unconditional permission provider in the product. No documents copied into
// course events; the copy below is the student's short exercise, not the source.
use aiworld_core::{
    attention::{Command, Device, Endpoint, Intent, Use},
    learn::{Action, FileOwner, Request},
    library::{Access, Action as LibraryAction, Item, Permit, Request as LibraryRequest, Target},
    life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Tier},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::Path;
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn library(
    s: &mut Sim,
    w: &str,
    a: u32,
    id: &str,
    action: LibraryAction,
) -> Result<Option<Target>> {
    let q = LibraryRequest {
        world_id: w.into(),
        request_id: id.into(),
        actor: a,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        action,
    };
    let r = s.library_command(
        Access::Player {
            world_id: w,
            actor: a,
        },
        q,
    )?;
    ensure!(r.accepted, "{:?}", r.reason);
    Ok(r.result)
}
fn attempt(s: &Sim, w: &str, a: u32, material: &Target, slot_ref: i64) -> Result<Option<Request>> {
    let Some(slot) = s.world.attention.last_slot(a, s.world.now) else {
        return Ok(None);
    };
    if slot.task_ref != slot_ref
        || slot.app_id != 134
        || slot.duration_minutes != 30
        || slot.start_minute != s.world.now.0
        || !s.world.attention.occupied(a, s.world.now)
    {
        return Ok(None);
    }
    let Some(material) = s.read_library(
        Access::Player {
            world_id: w,
            actor: a,
        },
        |shelf| shelf.article(material),
    )?
    else {
        return Ok(None);
    };
    // Extract the two numbers from the permitted reference; the course judge
    // still checks the resulting copy against the actual built-in brief.
    let (capacity, occupied) = material.note.split_once('/').context("bad material")?;
    let remaining = capacity
        .parse::<u32>()?
        .checked_sub(occupied.parse()?)
        .context("invalid numbers")?;
    Ok(Some(Request {
        world_id: w.into(),
        request_id: format!("exercise-{slot_ref}"),
        actor: a,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        action: Action::Submit {
            course: 1,
            module: 1,
            copy: format!("Свободно: {remaining}"),
            quoted_minor: 0,
        },
    }))
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let db = Path::new(&args[1]);
    let seed = args[2].parse()?;
    let mut s = Sim::create(db, pack()?, seed, 16, brain())?;
    s.run_until(s.world.start.plus_minutes(450))?;
    let mut adults = s
        .world
        .residents
        .values()
        .filter(|r| !r.real && r.age(s.world.now) >= 18 && life::available(r, s.world.now));
    let a = adults.next().context("no pupil")?.id;
    let t = adults.next().context("no teacher")?.id;
    let owner = FileOwner::open(db, &s.pack, a, true)?;
    let w = owner.desk()?.world_id;
    let target = library(
        &mut s,
        &w,
        t,
        "publish",
        LibraryAction::Save {
            previous: None,
            title: "Помещения".into(),
            note: "36/11".into(),
            permit: Permit::Reuse,
            item: Item::Description { work_id: None },
        },
    )?
    .unwrap();
    let pref = Intent {
        world_id: w.clone(),
        actor: a,
        request_id: "consent".into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        command: Command::Preference {
            willing: true,
            daily_minutes: 30,
        },
    };
    ensure!(s.attend(&w, pref)?.accepted);
    let use_device = |s: &Sim, id: &str| Intent {
        world_id: w.clone(),
        actor: a,
        request_id: id.into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        command: Command::Use {
            app_id: 134,
            endpoint: Endpoint {
                owner: a,
                device: Device::Phone,
            },
            activity: Use::Browse,
            duration_minutes: 30,
        },
    };
    s.god(
        vec![a],
        vec![
            GodOp::GiveItem {
                category: "smartphone".into(),
                tier: Tier::Standard,
            },
            GodOp::GiveItem {
                category: "mobile_plan_month".into(),
                tier: Tier::Standard,
            },
        ],
        "Выдано на время проверки",
    )?;
    let reserved = s.attend(&w, use_device(&s, "slot"))?;
    ensure!(
        reserved.accepted && reserved.cost_minutes == 30,
        "{:?}",
        reserved.reason
    );
    let slot = reserved.event_refs[0];
    let stale = attempt(&s, &w, a, &target, slot)?.context("expected reference")?;
    let mut wrong = target.clone();
    wrong.version += 1;
    ensure!(attempt(&s, &w, a, &wrong, slot)?.is_none());
    wrong = target.clone();
    wrong.world_id = "other".into();
    ensure!(attempt(&s, &w, a, &wrong, slot)?.is_none());
    ensure!(attempt(&s, &w, a, &target, slot + 1)?.is_none());
    let busy = s.attend(&w, use_device(&s, "double"))?;
    ensure!(!busy.accepted && busy.cost_minutes == 0);
    library(
        &mut s,
        &w,
        t,
        "withdraw",
        LibraryAction::Withdraw {
            target: target.clone(),
        },
    )?;
    ensure!(attempt(&s, &w, a, &target, slot)?.is_none());
    ensure!(owner.submit(stale)?.reason == "Stale");
    library(
        &mut s,
        &w,
        t,
        "view",
        LibraryAction::Access {
            target: target.clone(),
            permit: Permit::View,
        },
    )?;
    ensure!(attempt(&s, &w, a, &target, slot)?.is_none());
    library(
        &mut s,
        &w,
        t,
        "reuse",
        LibraryAction::Access {
            target: target.clone(),
            permit: Permit::Reuse,
        },
    )?;
    let q = attempt(&s, &w, a, &target, slot)?.context("missing grant")?;
    drop(s);
    let row = owner.submit(q.clone())?;
    ensure!(
        row.accepted && row.receipt.as_ref().unwrap().passed == Some(true),
        "{}",
        row.reason
    );
    ensure!(owner.submit(q)?.reason == "Replayed");
    let s = Sim::open_saved(db, pack()?, brain())?;
    ensure!(
        s.world.attention.reserved_today(a, s.world.now) == 30
            && s.world.paths[&a].skills["writing"].minutes == 30
    );
    println!(
        "{}",
        json!({"seed":seed,"pupil":a,"teacher":t,"source":target.id,"edition":target.version,"reservation":slot,"minutes":30,"double":busy.reason,"course_seq":row.event_refs[0],"after_reopen":owner.desk()?.cards[0].progress})
    );
    Ok(())
}
