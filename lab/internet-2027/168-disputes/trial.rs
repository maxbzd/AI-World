// Controlled scene builder/observer. Not part of the player command path.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Primitive, Tier},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::path::Path;
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let path = Path::new(&args[2]);
    let p = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
    let buy = || Primitive::Buy {
        category: "coffee_cafe".into(),
        tier: Tier::Standard,
        seller: Some(1),
    };
    if args[1] == "setup" {
        let seed = args[3].parse()?;
        let mut s = Sim::create_studio(path, p, seed, 20, brain)?;
        s.store.meta_set("studio", "pending")?;
        let people = (1..=20)
            .map(|i| {
                let mut r = s.studio_random_founder(i);
                r.age = 24 + i;
                r.real = false;
                r.cash = 650000.;
                r.occupation = None;
                r.profession = None;
                r.wage = 0.;
                r.city = "kyiv".into();
                r.district = "podilskyi".into();
                r
            })
            .collect();
        let firms = serde_json::from_value(
            json!({"firms":[{"owner":1,"name":"Вымышленная лавка","kind":"consulting","capital":150000}]}),
        )?;
        s.start_scenario(people, &format!("{:016x}", s.world.digest()), firms)?;
        s.run_until(SimTime(420))?;
        let cat = s.pack.classify("coffee cafe").unwrap().id.clone();
        let add = Primitive::AddProduct {
            business: 1,
            name: "Чашка".into(),
            category: cat,
            price_uah: 0.,
            quality: 0.55,
        };
        ensure!(s.act_now(1, "Меню", vec![add], s.world.now)?[0].ok);
        for id in [2, 3, 4] {
            let a = s.act_now(id, "За чашкой", vec![buy()], s.world.now)?;
            ensure!(a[0].ok, "{}", a[0].note);
        }
        let live = s
            .world
            .disputes
            .sales_for(2)
            .map(|(p, _)| p)
            .collect::<Vec<_>>();
        drop(s);
        let reopened = Sim::open_saved(
            path,
            Pack::load(Path::new("data/world/kyiv-2019"))?,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        ensure!(
            !live.is_empty()
                && reopened
                    .world
                    .disputes
                    .sales_for(2)
                    .map(|(p, _)| p)
                    .collect::<Vec<_>>()
                    == live,
            "studio cursor drift"
        );
    } else {
        let mut s = Sim::open_saved(path, p, brain)?;
        if args[1] == "buy" {
            let who = args[3].parse()?;
            let v = s.act_now(who, "За чашкой", vec![buy()], s.world.now)?;
            println!("{}", serde_json::to_string(&v)?);
            return Ok(());
        }
        if args[1] == "week" {
            s.run_until(s.world.now.plus_days(7))?;
        } else {
            ensure!(args[1] == "inspect")
        }
        println!(
            "{}",
            json!({"now":s.world.now.0,"wallets":[s.world.residents[&1].cash_minor,s.world.residents[&2].cash_minor],"till":s.world.businesses[&1].cash_minor,"relation":(1..=20).map(|id|s.world.residents[&id].relations.get(&1).copied().unwrap_or(0.)).collect::<Vec<_>>() })
        );
    }
    Ok(())
}
