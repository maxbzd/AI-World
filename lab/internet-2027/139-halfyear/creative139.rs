//! Disposable lab adapter for the same native commands that the R6 portfolio screen uses.
//! Not a UI test and not installed into the game.
use aiworld_core::{creative::{Access, Request}, mind::{Brain, CacheMode}, mock::MockMind,
                   pack::Pack, sim::Sim};
use anyhow::{Context, Result, bail};
use std::{io::{self, Read}, path::Path};

fn main() -> Result<()> {
    let a: Vec<_> = std::env::args().collect();
    if a.len() != 5 { bail!("usage: creative139 DB SCOPE ACTOR view|act"); }
    let mut sim = Sim::open_saved(Path::new(&a[1]), Pack::load(Path::new("data/world/kyiv-2019"))?,
                                  Brain::new(Box::new(MockMind), CacheMode::Record))?;
    let actor = a[3].parse::<u32>().context("actor")?;
    let access = Access::God { world_id: &a[2], actor };
    match a[4].as_str() {
        "view" => println!("{}", sim.creative_view(access, false)?),
        "act" => {
            let mut raw=String::new(); io::stdin().read_to_string(&mut raw)?;
            let cmd: Request = serde_json::from_str(&raw)?;
            println!("{}", serde_json::to_string(&sim.creative_command(access,cmd)?)?);
        }
        _ => bail!("unknown operation"),
    }
    Ok(())
}
