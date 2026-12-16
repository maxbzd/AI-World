//! Batch oracle for #68. A line is [request, actual text]; no actor or deal ID.
//! No DB, reflection or cash transfer is involved in a counterfactual check.
use aiworld_core::society::routine::Request;
use std::io::{self, BufRead, Write};

fn main() -> anyhow::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let (request, text): (Request, String) = serde_json::from_str(&line?)?;
        writeln!(out, "{}", request.inspect(&text).is_ok())?;
    }
    out.flush()?;
    Ok(())
}
