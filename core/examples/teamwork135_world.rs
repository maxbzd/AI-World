//! Controlled synthetic test fixture. All state changes go through the native Sim.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::Path;
fn play(s: &mut Sim, who: u32, op: Primitive) -> Result<()> {
    let out = s.act_now(who, "Проверка вымышленной команды", vec![op], s.world.now)?;
    ensure!(out.iter().any(|a| a.ok), "Native action refused: {out:?}");
    Ok(())
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let cmd = args.get(1).context("setup/dismiss/close")?;
    let file = Path::new(args.get(2).context("world file")?);
    let p = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = if cmd == "setup" {
        Sim::create(file, p, args[3].parse()?, 24, brain)?
    } else {
        Sim::open_saved(file, p, brain)?
    };
    s.prefetch = 0;
    if cmd == "dismiss" {
        let id = args[3].parse()?;
        ensure!(s.world.residents[&id].employer.is_some());
        s.god(
            vec![id],
            vec![GodOp::SetJob {
                profession: None,
                wage_uah: 0.,
            }],
            "Контрольное увольнение",
        )?;
        ensure!(s.world.residents[&id].employer.is_none());
        return Ok(());
    }
    if cmd == "close" {
        play(
            &mut s,
            args[3].parse()?,
            Primitive::StopProject {
                project: args[4].parse()?,
            },
        )?;
        return Ok(());
    }
    ensure!(cmd == "setup");
    let ids: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(s.world.now) >= 20)
        .map(|r| r.id)
        .collect();
    ensure!(ids.len() >= 3);
    let owner = ids[0];
    s.god(
        vec![owner],
        vec![GodOp::AddCash { uah: 500000. }],
        "Контрольный капитал: не естественный спрос",
    )?;
    play(
        &mut s,
        owner,
        Primitive::StartBusiness {
            name: "Тестовая артель".into(),
            archetype: "consulting".into(),
            pitch: "Синтетическая рабочая группа".into(),
            capital_uah: 300000.,
        },
    )?;
    let firm = s
        .world
        .businesses
        .values()
        .find(|b| b.owner == owner && b.open)
        .context("company not created")?
        .id;
    let mut employee = None;
    let mut offers = 0;
    for id in &ids[1..] {
        offers += 1;
        let _ = s.act_now(
            owner,
            &format!("Добровольное предложение работы жителю №{id}"),
            vec![Primitive::Hire {
                business: firm,
                person: *id,
                wage_uah: 40000.,
            }],
            s.world.now,
        )?;
        if s.world.residents[id].employer == Some(firm) {
            employee = Some(*id);
            break;
        }
    }
    let employee = employee.context("no hire: no synthetic success invented")?;
    play(
        &mut s,
        owner,
        Primitive::Collaborate {
            with: employee,
            title: "Макет карты".into(),
            brief: "Подготовить два листа".into(),
        },
    )?;
    let project = s
        .world
        .projects
        .for_member(owner)
        .find(|p| p.team.contains(&employee))
        .context("native project missing")?
        .id;
    play(
        &mut s,
        employee,
        Primitive::ProjectReply {
            project,
            accept: true,
        },
    )?;
    play(
        &mut s,
        owner,
        Primitive::Contribute {
            project,
            entry: "Проверен масштаб макета".into(),
            minutes: 30,
        },
    )?;
    println!(
        "{}",
        json!({"owner":owner,"employee":employee,"firm":firm,"project":project,"offers":offers})
    );
    Ok(())
}
