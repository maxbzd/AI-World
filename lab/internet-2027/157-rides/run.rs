#[allow(dead_code)]
#[path = "fixture.rs"]
mod fixture;
use aiworld_core::{rides::Platform, sim::Sim};
use anyhow::{Result, bail};
use fixture::*;
use serde_json::json;
use std::path::Path;

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let path = Path::new(&args[2]);
    let mut s = if args[1] == "new" {
        Sim::create(path, pack(), args[3].parse()?, 24, brain())?
    } else {
        open(path)?
    };
    let out = match args[1].as_str() {
        "new" | "audit" => audit(&s)?,
        "setup" => {
            let platform = match args[3].as_str() {
                "Uber" => Platform::Uber,
                "Bolt" => Platform::Bolt,
                _ => bail!("Uber / Bolt"),
            };
            let a = prepare(&mut s, platform)?;
            let balances = balances(&s, &a);
            let stamp = s.ride_stamp()?;
            if args.get(4).is_some_and(|v| v == "appointment") {
                appointment(&s, &a, s.world.now.plus_minutes(35))?;
            }
            json!({"actors":a,"balances":balances,"stamp_before_appointment":stamp})
        }
        "cash" => {
            let rider: u32 = args[3].parse()?;
            let driver: u32 = args[4].parse()?;
            let service: u32 = args[5].parse()?;
            json!([
                s.world.residents[&rider].cash_minor,
                s.world.residents[&driver].cash_minor,
                s.world.businesses[&service].cash_minor
            ])
        }
        _ => bail!("new/audit/setup/cash"),
    };
    println!("{out}");
    Ok(())
}
