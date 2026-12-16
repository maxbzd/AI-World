//! Driver only. Link against #44's own locked aiworld-core; never synthesise an event.
//! Invoked by check.py in an isolated directory, not a general save converter.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
};
use std::{env, fs, path::Path};

const TITLE: &str = "Мастер звуковых прогулок";
const WRITER: &str = "0fa13f31caf0718bbce20ee7916ca72a648cbe9b";

fn main() -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(env!("WRITER_SHA"), WRITER);
    let dir = env::current_dir()?;
    let key = env::var("LAB79_COPY")?;
    assert!(
        key.chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    );
    assert!(!key.is_empty());
    let db = dir.join("worlds").join(&key).join("world.db");
    assert_eq!(db.canonicalize()?, db);
    assert_eq!(fs::read_to_string(dir.join(".lab79"))?, key);
    let pack = Pack::load(Path::new(&env::var("LAB79_PACK")?))?;
    let mut sim = Sim::open_saved(&db, pack, Brain::new(Box::new(MockMind), CacheMode::Record))?;
    let hero = &sim.world.residents[&1];
    assert_eq!(sim.world.residents.len(), 12);
    assert_eq!(hero.name, "Алла Гай");
    assert!(!hero.real);
    assert_eq!(hero.profession.as_deref(), Some("cashier"));
    let actions = sim.act_now(
        1,
        "Вернуться к звуковым прогулкам",
        vec![Primitive::ChangeProfession {
            profession: TITLE.into(),
        }],
        sim.world.now,
    )?;
    assert_eq!(actions.len(), 1);
    assert!(actions[0].ok);
    assert!(actions[0].effects.iter().any(|(id, d)| *id == 1
        && matches!(d, Delta::ResumeTrade { title, field }
            if title == TITLE && field == "service")));
    println!("{WRITER}");
    Ok(())
}
