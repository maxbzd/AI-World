//! Baseline is runnable against the untouched engine.
#[path = "../../lab/internet-2027/100-addresses/base.rs"]
mod base;

fn main() -> anyhow::Result<()> {
    base::run()
}
