//! Disposable pinned-peer probe only. All ids, devices, mailboxes, products and bodies are fictional.
use aiworld_core::{
    attention::{Command, Device, Endpoint, Intent, Use},
    calendar120, mail116,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Tier},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::Path;
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn cal(db: &Path, actor: u32, op: Option<Value>) -> Result<Value> {
    let v = calendar120::execute(
        db,
        serde_json::from_value(json!({"type":"view","actor":actor}))?,
    )?;
    if let Some(op) = op {
        calendar120::execute(
            db,
            serde_json::from_value(
                json!({"type":"act","actor":actor,"world_id":v["world_id"],"expected_now":v["now"],"expected_revision":v["revision"],"request_id":format!("joint:{}:{}",actor,v["revision"]),"op":op}),
            )?,
        )
    } else {
        Ok(v)
    }
}
fn mail(db: &Path, x: Value) -> Result<Value> {
    mail116::execute(db, serde_json::from_value(x)?)
}
fn m_op(db: &Path, id: u32, op: Value) -> Result<Value> {
    let s = mail(db, json!({"type":"status"}))?;
    mail(
        db,
        json!({"type":"act","request":{"world_id":s["world_id"],"actor":id,"key":format!("joint:{}:{}",id,s["revision"]),"revision":s["revision"],"op":op}}),
    )
}
fn slot(sim: &mut Sim, who: u32, c: Command) -> Result<i64> {
    let rev = sim.world.attention.revision();
    let req = Intent {
        world_id: "calendar120-joint".into(),
        request_id: format!("r:{who}:{rev}"),
        actor: who,
        expected_revision: rev,
        expected_minute: sim.world.now.0,
        command: c,
    };
    let r = sim.attend("calendar120-joint", req)?;
    ensure!(r.accepted, "actual №95 rejected: {:?}", r.reason);
    Ok(r.event_refs[0])
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let db = Path::new(&args[1]);
    let pack = Path::new(&args[2]);
    let mut sim = Sim::create(db, Pack::load(pack)?, 120095, 8, brain())?;
    sim.god(
        vec![1, 2],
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
        "Контрольные телефоны вымышленного мира",
    )?;
    sim.run_until(SimTime(1200))?;
    drop(sim);
    cal(db, 0, Some(json!({"kind":"switch","on":true})))?;
    cal(
        db,
        1,
        Some(
            json!({"kind":"create","service":"meet","agenda":"Синтетический отбор","local_start":1200,"duration":30}),
        ),
    )?;
    cal(db, 1, Some(json!({"kind":"invite","person":2,"room":1})))?;
    let room_token = format!(
        "sim-calendar:{}:1:v1",
        cal(db, 1, None)?["world_id"].as_str().unwrap()
    );
    let st = mail(db, json!({"type":"switch","on":true}))?;
    let sent = m_op(
        db,
        1,
        json!({"kind":"send","letter":{"from":{"kind":"person","id":1},"to":{"kind":"person","id":2},"subject":"Встреча внутри мира","text":room_token,"invitation":true}}),
    )?;
    let seq = sent["event"]
        .as_i64()
        .ok_or_else(|| anyhow::anyhow!("Нет нативной почтовой квитанции: {sent}"))?;
    m_op(db, 2, json!({"kind":"respond","message":seq,"accept":true}))?;
    let msg = mail(
        db,
        json!({"type":"view","world_id":st["world_id"],"actor":2}),
    )?;
    ensure!(
        msg["messages"]
            .as_array()
            .unwrap()
            .iter()
            .any(|m| m["id"] == seq
                && m["received"] == true
                && m["answer"] == true
                && m["text"] == room_token
                && m["from"]["id"] == 1
                && m["to"]["id"] == 2),
        "Письмо не принадлежит получателю"
    );
    ensure!(
        cal(db, 2, None)?["rooms"][0]["answer"] == "invited",
        "Ответ на письмо не должен автоматически отметить явку"
    );
    cal(
        db,
        2,
        Some(json!({"kind":"reply","room":1,"answer":"accepted","local_alternative":null})),
    )?;
    for id in [1, 2] {
        cal(db, id, Some(json!({"kind":"attend","room":1,"delay":0})))?;
    }
    let mut sim = Sim::open_saved(db, Pack::load(pack)?, brain())?;
    let mut slots = vec![];
    for (rid, dur) in [(1, 20), (2, 15)] {
        slot(
            &mut sim,
            rid,
            Command::Preference {
                willing: true,
                daily_minutes: 45,
            },
        )?;
        slots.push(slot(
            &mut sim,
            rid,
            Command::Use {
                app_id: 12002,
                endpoint: Endpoint {
                    owner: rid,
                    device: Device::Phone,
                },
                activity: Use::Video,
                duration_minutes: dur,
            },
        )?);
    }
    sim.run_until(SimTime(1230))?;
    let budget = [
        sim.world.attention.reserved_today(1, sim.world.now),
        sim.world.attention.reserved_today(2, sim.world.now),
    ];
    drop(sim);
    let host = cal(db, 1, None)?;
    let guest = cal(db, 2, None)?;
    ensure!(
        host["rooms"][0]["attended_minutes"] == 15
            && guest["rooms"][0]["attended_minutes"] == 15
            && budget == [20, 15],
        "Не совпали интервалы и общий бюджет"
    );
    println!(
        "{}",
        json!({"mail_seq":seq,"slot_refs":slots,"reserved":budget,"actual":[15,15],"world":"synthetic","calendar_receipts":[host["rooms"][0]["event_refs"].clone(),guest["rooms"][0]["event_refs"].clone()]})
    );
    Ok(())
}
