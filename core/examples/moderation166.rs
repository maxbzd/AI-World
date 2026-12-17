//! Acceptance harness. Refuse non-fresh profiles and require explicit opt-in.
#[path = "../../lab/internet-2027/166-moderation/rig.rs"]
mod rig;
use anyhow::{Result, ensure};
use serde_json::json;
use std::path::PathBuf;
fn main() -> Result<()> {
    ensure!(
        std::env::var("AIWORLD_MODERATION").as_deref() == Ok("1"),
        "opt in first"
    );
    let mut args = std::env::args().skip(1);
    let p = PathBuf::from(args.next().expect("synthetic database copy"));
    let mode = args.next().unwrap_or_else(|| "full".into());
    ensure!(
        matches!(mode.as_str(), "full" | "prepare" | "control"),
        "full, prepare or control"
    );
    let mut t = rig::Trial::open(&p);
    let w = &t.sim().world;
    ensure!(
        w.now == w.start
            && w.residents.len() == 16
            && w.residents.values().all(|r| !r.real)
            && t.host.status()?["revision"] == 17,
        "use a fresh copy of a synthetic 16-resident profile"
    );
    let seed = w.seed;
    let result = if mode == "control" {
        t.clubs();
        if let Some(minutes) = args.next() {
            let n: i64 = minutes.parse()?;
            ensure!((0..=1440).contains(&n), "invalid idle interval");
            t.advance(n);
        }
        json!({"mode":"clubs_only"})
    } else {
        t.prepare();
        if mode == "prepare" {
            json!({"mode":"elected","actions":t.trace})
        } else {
            t.exercise()
        }
    };
    println!(
        "{}",
        json!({"seed":seed,"minute":t.sim().world.now.0,"state":result})
    );
    Ok(())
}
