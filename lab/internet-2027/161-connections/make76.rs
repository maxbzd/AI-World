// Compiled *inside the pinned original #76*, never use a manually inserted
// metadata row as evidence that the actual dependency produces this save.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    relationships::{Frequency, Options},
    sim::Sim,
};
fn main() -> anyhow::Result<()> {
    let db = std::env::args_os().nth(1).unwrap();
    Sim::create_with_relationships(
        std::path::Path::new(&db),
        Pack::load(std::path::Path::new("data/world/kyiv-2019"))?,
        161076,
        16,
        Brain::new(Box::new(MockMind), CacheMode::Record),
        false,
        Options {
            different_only: true,
            frequency: Frequency::Off,
            activities: false,
            express: false,
        },
    )?;
    Ok(())
}
