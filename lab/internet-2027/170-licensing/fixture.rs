//! Lab only: an owner explicitly commissions two originals and opens two fictional firms.
//! Uses actual R6 decisions, monthly publication, hiring and balances, not SQL inserts.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, bail, ensure};
use serde_json::json;
use std::path::Path;
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(
        args.len() >= 3,
        "usage: fixture stage|move|state DB [author company]"
    );
    let mut s = Sim::open_saved(
        Path::new(&args[2]),
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    match args[1].as_str() {
        "stage" => {
            let ids: Vec<_> = s
                .world
                .residents
                .values()
                .filter(|r| !r.real && r.alive && r.age(s.world.now) >= 18 && r.works.is_empty())
                .map(|r| r.id)
                .take(5)
                .collect();
            ensure!(ids.len() == 5, "five fictional adults required");
            let (a, b, c, d, e) = (ids[0], ids[1], ids[2], ids[3], ids[4]);
            for (id, title) in [
                (a, "Фонарщики вымышленного порта"),
                (c, "Другой оригинал с тем же номером"),
            ] {
                let z = s.act_now(
                    id,
                    "Сочинить стихи",
                    vec![Primitive::CreateWork {
                        work: "poem".into(),
                        title: title.into(),
                    }],
                    s.world.now,
                )?;
                ensure!(z.iter().any(|x| x.ok), "work refused");
            }
            s.run_until(s.world.now.plus_minutes(32 * 1440))?;
            ensure!(
                s.world.residents[&a]
                    .works
                    .iter()
                    .any(|x| x.id == 1 && x.published.is_some())
                    && s.world.residents[&c]
                        .works
                        .iter()
                        .any(|x| x.id == 1 && x.published.is_some()),
                "both originals must actually publish"
            );
            let mut companies = vec![];
            for (id, name) in [
                (d, "Вымышленное издательство Сапфир"),
                (e, "Вымышленное издательство Мел"),
            ] {
                s.god(
                    vec![id],
                    vec![GodOp::SetCash { uah: 2_000_000.0 }],
                    "Контрольные средства, не органический доход",
                )?;
                let z = s.act_now(
                    id,
                    "Открыть издательство",
                    vec![Primitive::StartBusiness {
                        name: name.into(),
                        archetype: "local_service".into(),
                        pitch: "Вымышленное издательство района".into(),
                        capital_uah: 500_000.0,
                    }],
                    s.world.now,
                )?;
                ensure!(z.iter().any(|x| x.ok), "could not create publisher");
                companies.push(
                    *s.world
                        .businesses
                        .iter()
                        .find(|(_, x)| x.owner == id && x.name == name)
                        .context("missing created firm")?
                        .0,
                );
            }
            let first_hire = hire(&mut s, a, companies[0])?;
            println!(
                "{}",
                json!({"first_hire":first_hire,"author":a,"operator":b,"team":c,"publisher_owner":d,"other":e,"publisher":companies[0],"other_company":companies[1],"minute":s.world.now.0})
            );
        }
        "move" => {
            let person = args.get(3).context("author")?.parse()?;
            let firm = args.get(4).context("company")?.parse()?;
            let changed = hire(&mut s, person, firm)?;
            println!(
                "{}",
                json!({"accepted":changed,"employer":s.world.residents[&person].employer})
            );
        }
        "stale" => {
            use aiworld_core::licensing170 as l;
            let who: u32 = args[3].parse()?;
            let sale: i64 = args[4].parse()?;
            let db = Path::new(&args[2]);
            let pack = Path::new("data/world/kyiv-2019");
            let mode = |m: serde_json::Value| -> Result<serde_json::Value> {
                l::local(db, pack, who, serde_json::from_value(m)?, true)
            };
            let d = mode(json!({"mode":"desk"}))?;
            let result = mode(
                json!({"mode":"submit","request":{"world":d["world"],"key":"fresh-owner","expected":d["revision"],"minute":d["minute"],"op":{"op":"refund","sale":sale}}}),
            )?;
            let committed = result["receipt"]["seq"].as_i64().context("no refund")?;
            ensure!(
                s.god(vec![who], vec![GodOp::AddCash { uah: 1.0 }], "stale writer")
                    .is_err()
            );
            ensure!(
                s.act_now(
                    who,
                    "stale action",
                    vec![Primitive::Post {
                        text: "must not publish".into(),
                        topic: "fixture".into()
                    }],
                    s.world.now
                )
                .is_err()
            );
            ensure!(s.run_until(s.world.now.plus_days(1)).is_err());
            ensure!(mode(json!({"mode":"desk"}))?["revision"] == committed);
            println!("{}", json!({"stale_writes_rejected":3,"refund":committed}));
        }
        "state" => {
            println!(
                "{}",
                json!({"minute":s.world.now.0,"balances":s.world.residents.iter().map(|(id,r)|(id,r.cash_minor)).collect::<std::collections::BTreeMap<_,_>>(),"firms":s.world.businesses.iter().map(|(id,b)|(id,b.cash_minor)).collect::<std::collections::BTreeMap<_,_>>(),"employers":s.world.residents.iter().map(|(id,r)|(id,r.employer)).collect::<std::collections::BTreeMap<_,_>>() })
            );
        }
        _ => bail!("unknown mode"),
    }
    Ok(())
}
fn hire(s: &mut Sim, author: u32, firm: u32) -> Result<bool> {
    let owner = s.world.businesses[&firm].owner;
    for _ in 0..48 {
        s.act_now(
            owner,
            "Предложить автору перейти в издательство",
            vec![Primitive::Hire {
                business: firm,
                person: author,
                wage_uah: 100_000.0,
            }],
            s.world.now,
        )?;
        if s.world.residents[&author].employer == Some(firm) {
            return Ok(true);
        }
        s.run_until(s.world.now.plus_minutes(60))?;
    }
    Ok(false) // a resident can refuse: retain the negative result rather than forcing employment
}
