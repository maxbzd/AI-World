//! Deliberate, fictional studio cohort for missing strata, not a prevalence estimate.
//! This only prepares initial conditions. Use the ordinary aiworld run command afterwards.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Occupation, WorkSchedule},
    pack::Pack,
    sim::Sim,
    studio::Founder,
};
use anyhow::{Result, ensure};
use std::{env, path::Path};

fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    ensure!(args.len() == 3, "inclusion176-studio NEW_DB SEED");
    let db = Path::new(&args[1]);
    ensure!(!db.exists(), "new synthetic DB only");
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mut sim = Sim::create_studio(
        db,
        pack,
        args[2].parse()?,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    // Same explicit draft lifecycle as app/src/worlds.rs; create_studio alone
    // intentionally leaves the host metadata unset.
    sim.store.meta_set("studio", "pending")?;
    ensure!(sim.studio_open(), "studio did not enter its editable phase");
    let rev = format!("{:016x}", sim.world.digest());
    let mut people: Vec<_> = sim
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, sim.world.now))
        .collect();
    let city = people[0].city.clone();
    let district = people[0].district.clone();
    for (i, p) in people.iter_mut().enumerate() {
        let mut native = sim.studio_random_founder(176700 + i as u32);
        native.id = p.id;
        native.real = false;
        native.city = city.clone();
        native.district = district.clone();
        native.age = [16, 22, 33, 46, 58, 68][i % 6];
        native.cash = [0., 400., 4_000., 40_000.][i % 4];
        native.body.energy = 82.;
        native.profession = None;
        native.occupation = None;
        native.wage = 0.;
        if native.age >= 18 {
            let schedule = [
                WorkSchedule::Shifts,
                WorkSchedule::PartTime,
                WorkSchedule::FullTime,
                WorkSchedule::Freelance,
            ][i % 4];
            native.profession = Some("Сотрудник районной мастерской".into());
            native.occupation = Some(Occupation {
                field: "engineering".into(),
                schedule,
            });
            native.wage = if schedule == WorkSchedule::Freelance {
                0.
            } else {
                9000.
            };
        }
        *p = native;
    }
    sim.start_cast(people, &rev)?;
    ensure!(!sim.studio_open());
    println!(
        "synthetic-studio seed={} size={} digest={:016x}",
        sim.world.seed,
        sim.world.residents.len(),
        sim.world.digest()
    );
    Ok(())
}
