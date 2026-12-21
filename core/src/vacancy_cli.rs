//! Owner console requests use the same protocol as the desktop route.
use anyhow::{Result, ensure};
use std::{
    io::{self, Read},
    path::Path,
};
pub fn run(db: &Path) -> Result<()> {
    let mut text = Vec::new();
    io::stdin().take(16385).read_to_end(&mut text)?;
    ensure!(text.len() <= 16384, "запрос слишком большой");
    let i = serde_json::from_slice(&text)?;
    let v = aiworld_core::vacancies::dispatch(db, i)?;
    println!("{}", serde_json::to_string(&v)?);
    Ok(())
}
