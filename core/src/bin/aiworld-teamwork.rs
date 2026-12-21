//! Player-operated, offline interface to a real R6 save. One JSON request on stdin.
use anyhow::{Context, Result, ensure};
use std::io::Read;
fn main() -> Result<()> {
    let db = std::env::args_os()
        .nth(1)
        .context("Usage: aiworld-teamwork WORLD.db < request.json")?;
    let mut s = String::new();
    std::io::stdin().lock().take(65537).read_to_string(&mut s)?;
    ensure!(s.len() <= 65536, "Слишком большой запрос");
    let v = aiworld_core::teamwork::call(std::path::Path::new(&db), serde_json::from_str(&s)?)?;
    println!("{}", serde_json::to_string(&v)?);
    Ok(())
}
