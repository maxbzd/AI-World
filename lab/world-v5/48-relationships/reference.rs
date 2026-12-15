//! No policy module, no patch. Generate a synthetic R6 save and clock/digest controls.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
};
use anyhow::{Result, ensure};
use std::path::Path;

fn main() -> Result<()> {
    let db = Path::new("r6-lab48.db");
    ensure!(!db.exists(), "use an empty working directory");
    for seed in 480001..=480008 {
        let n = [16, 48, 16, 48][(seed - 480001) as usize % 4];
        let days = if (seed - 480001) % 4 < 2 { 90 } else { 180 };
        let mut s = Sim::create_studio(
            if seed == 480001 {
                db
            } else {
                Path::new(":memory:")
            },
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?,
            seed,
            n,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )?;
        s.run_until(s.world.start.plus_days(days))?;
        let journal = serde_json::to_vec(&s.store.load_events()?)?;
        println!(
            "{} {:016x} {:016x}",
            seed,
            s.world.digest(),
            fnv1a(&journal)
        );
    }

    // A player-authored, one-direction R6 couple. Acceptance rules for new
    // worlds must never be retroactively run on this old journal.
    let mut old = Sim::create_studio(
        Path::new("r6-pair.db"),
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?,
        480008,
        2,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    old.store.meta_set("studio", "pending")?;
    let mut cast: Vec<_> = (1..=2).map(|i| old.studio_random_founder(i)).collect();
    for f in &mut cast {
        f.age = 29;
        f.sex = aiworld_core::model::Sex::Female;
        f.occupation = None;
        f.profession = None;
        f.wage = 0.;
        f.name = format!("Fixture {}", f.id);
    }
    let backstory = serde_json::from_value(serde_json::json!({"links":[{
        "from":1,"to":2,"kind":"пара","scores":[90,90,90,0,90,0],"story":"synthetic"}]}))?;
    old.start_scenario(cast, &format!("{:016x}", old.world.digest()), backstory)?;
    ensure!(old.world.residents[&1].partner == Some(2));
    Ok(())
}
