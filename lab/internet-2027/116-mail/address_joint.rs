// Temporary joint-worktree executable only. Real №100 types; not an external URL or provider.
use aiworld_core::{
    addresses::{Access, Action, Kind, Link, ObjectRef, Request, Resolution},
    mail116::{Input, execute},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::path::Path;
fn mail(db: &Path, v: Value) -> Result<Value> {
    execute(db, serde_json::from_value::<Input>(v)?)
}
fn open(db: &Path, pack: &Path) -> Result<Sim> {
    Sim::open_saved(
        db,
        Pack::load(pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}
fn main() -> Result<()> {
    let a: Vec<_> = std::env::args().collect();
    ensure!(a.len() == 3, "mail116_address_joint DB PACK");
    let db = Path::new(&a[1]);
    let pack = Path::new(&a[2]);
    let s = mail(db, json!({"type":"switch","on":true}))?;
    let sc = s["world_id"].as_str().context("scope")?;
    let actor = 1;
    let to = 2;
    let access = Access::Enabled {
        world_id: sc,
        actor: Some(actor),
    };
    let reader = Access::Enabled {
        world_id: sc,
        actor: Some(to),
    };
    let post = |s: &mut Sim, txt: &str| -> Result<u32> {
        let id = s.world.next_post_id();
        let v = s.act_now(
            actor,
            "Тест редакции",
            vec![Primitive::Post {
                text: txt.into(),
                topic: "почта".into(),
            }],
            s.world.now,
        )?;
        ensure!(v.len() == 1 && v[0].ok);
        Ok(id)
    };
    let addr = |s: &mut Sim, action| -> Result<()> {
        let rev = s.world.journal_revision;
        let r = Request {
            world_id: sc.into(),
            actor,
            request_id: format!("addr-{rev}"),
            expected_revision: rev,
            expected_minute: s.world.now.0,
            target: "note116.sim".into(),
            action,
        };
        let v = s.address_command(
            Access::Enabled {
                world_id: sc,
                actor: Some(actor),
            },
            r,
        )?;
        ensure!(v.accepted, "address: {:?}", v.reason);
        Ok(())
    };
    let bind = |id: u32| Action::Bind {
        page: ObjectRef {
            world_id: sc.into(),
            kind: Kind::Post,
            id: id.into(),
            version: 1,
            site_id: None,
        },
    };
    let pointer = {
        let mut sim = open(db, pack)?;
        let old = post(&mut sim, "Первый выпуск")?;
        addr(
            &mut sim,
            Action::Register {
                days: 7,
                amount_minor: 700,
            },
        )?;
        addr(&mut sim, bind(old))?;
        let Resolution::Open { link } =
            sim.read_addresses(access, |d| d.lookup("note116.sim", None))?
        else {
            anyhow::bail!("missing initial article")
        };
        link
    };
    let act = |op: Value| -> Result<i64> {
        let rev = mail(db, json!({"type":"status"}))?["revision"]
            .as_i64()
            .unwrap();
        let v = mail(
            db,
            json!({"type":"act","request":{"actor":actor,"revision":rev,"world_id":sc,"key":format!("mail-{rev}"),"op":op}}),
        )?;
        v["event"].as_i64().context("receipt")
    };
    let boxof = |id| json!({"kind":"person","id":id});
    let doc = act(
        json!({"kind":"document","name":"Закладка на редакцию","text":serde_json::to_string(&pointer)?}),
    )?;
    act(json!({"kind":"share","document":doc,"with":boxof(to),"allow":true}))?;
    let msg = act(
        json!({"kind":"send","letter":{"from":boxof(actor),"to":boxof(to),"subject":"Выпуск","text":"Закладка на конкретную версию","attachments":[doc]}}),
    )?;
    let part = |who: u32| -> Result<Value> {
        let v = mail(db, json!({"type":"view","actor":who,"world_id":sc}))?;
        Ok(v["messages"]
            .as_array()
            .unwrap()
            .iter()
            .find(|row| row["id"] == msg)
            .map_or(Value::Null, |row| row["attachments"][0].clone()))
    };
    ensure!(part(3)?.is_null());
    let seen = part(to)?;
    let saved: Link = serde_json::from_str(seen["text"].as_str().context("no visible link")?)?;
    ensure!(saved == pointer);
    let mut sim = open(db, pack)?;
    ensure!(matches!(
        sim.read_addresses(reader, |d| d.follow(&saved))?,
        Resolution::Open { .. }
    ));
    let fresh = post(&mut sim, "Второй выпуск")?;
    addr(&mut sim, bind(fresh))?;
    ensure!(sim.read_addresses(reader, |d| d.follow(&saved))? == Resolution::Archived);
    let Resolution::Open { link } =
        sim.read_addresses(reader, |d| d.lookup("note116.sim", None))?
    else {
        anyhow::bail!("missing revised article")
    };
    ensure!(link.destination.id == u64::from(fresh));
    drop(sim);
    act(json!({"kind":"share","document":doc,"with":boxof(to),"allow":false}))?;
    ensure!(part(to)? == json!({"state":"closed"}));
    let sim = open(db, pack)?;
    ensure!(sim.read_addresses(reader, |d| d.follow(&saved))? == Resolution::Archived);
    println!(
        "{}",
        json!({"address_sha":"adbee3f6a642a713d0453d8220cc146ef2ecaa34","attachment":doc,"message":msg,"saved_link_state_after_rebind":"archived","fresh_destination":fresh,"restored_revoked_attachment":"closed","adapter":"lab only; no clickable address resolver in standalone R6"})
    );
    Ok(())
}
