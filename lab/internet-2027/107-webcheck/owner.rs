//! Only copied to the disposable tree. Operates on a stopped synthetic Desktop profile.
use aiworld_core::{
    addresses as a, hosting as h,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    registry as r,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::Path;

fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let db_name = args.next().expect("synthetic db");
    let path = Path::new(&db_name);
    let q: Value = serde_json::from_str(&args.next().expect("request"))?;
    let world_id = q["world_id"].as_str().unwrap();
    ensure!(path.is_file() && path.file_name().unwrap() == "world.db");
    ensure!(path.parent().unwrap().file_name().unwrap() == world_id);
    ensure!(path.ancestors().any(|d| d.join(".synthetic107").is_file()));
    let open = || {
        Sim::open_saved(
            path,
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
    };
    let mut s = open()?;
    ensure!(s.world.seed == q["seed"].as_u64().unwrap());
    let actor = u32::try_from(q["actor"].as_u64().unwrap())?;
    let user = &s.world.residents[&actor];
    ensure!(!user.real && user.alive && user.age(s.world.now) >= 18);
    let balance = |s: &Sim| s.world.residents[&actor].cash_minor;
    let before = balance(&s);
    let head = s.world.journal_revision;
    let mut req = json!({"request_id":format!("owner107:{head}"), "world_id":world_id,
        "expected_revision":head,"expected_minute":s.world.now.0,"actor":actor,
        "target":q["target"],"action":q["action"]});
    let reg = r::Access::Enabled { world_id, actor: Some(actor) };
    let (first, repeat) = match q["op"].as_str().unwrap() {
        "registry" => {
            let cmd: r::Request = serde_json::from_value(req)?;
            (json!(s.registry_command(reg, cmd.clone())?),json!(s.registry_command(reg, cmd)?))
        }
        "address" => {
            let access = a::Access::Enabled { world_id, actor: Some(actor) };
            let cmd: a::Request = serde_json::from_value(req)?;
            (json!(s.address_command(access, cmd.clone())?),json!(s.address_command(access, cmd)?))
        }
        "rent" => {
            let site: r::ObjectRef = serde_json::from_value(req["target"].take())?;
            let r::Resolution::Open { card } = s.read_registry(reg, |d| d.resolve(&site))? else {
                anyhow::bail!("unavailable registered site")
            };
            ensure!(card.owner == Some(r::Owner::Resident(actor)));
            let r::Details::Site { site_id, .. } = card.details else {
                anyhow::bail!("not a site")
            };
            let version = card.target.version.unwrap();
            let cmd = h::Request {
                request_id: format!("hosting107:{head}"),
                actor: Some(actor), site_id, version, world_id: world_id.into(),
                expected_revision: head, expected_minute: s.world.now.0,
                action: h::Action::Rent {tariff: h::Tariff::Start, quoted_minor:1200},
            };
            let authorize = |s: &Sim| h::Access::Authorized(h::Grant {
                world_id, principal:h::Principal::Resident(actor), site_id, owner_id:actor,
                version, revision:s.world.journal_revision, minute:s.world.now.0,
            });
            let first = s.host_site(authorize(&s), cmd.clone())?;
            let again = s.host_site(authorize(&s), cmd)?;
            (json!(first),json!(again))
        }
        _ => anyhow::bail!("unknown lab operation"),
    };
    ensure!(first["accepted"] == true && repeat["reason"] == "replayed", "{first} {repeat}");
    ensure!(s.world.journal_revision == head+1);
    let digest = s.world.digest();
    drop(s);
    let s = open()?;
    ensure!(s.world.digest() == digest && s.world.journal_revision == head+1);
    println!("{}",json!({"seq":head+1,"receipt":first,"delta_minor":balance(&s)-before}));
    Ok(())
}
