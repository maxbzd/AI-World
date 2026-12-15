"""Assemble the R6 experiment in a disposable tree, never in a user's checkout."""
import argparse
import io
import os
from pathlib import Path
import shutil
import subprocess as sp
import tarfile
import tempfile

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]
BASE = "86012594a125a26329bc48994f3e4eafa3d65279"


def replace(file, before, after):
    text = file.read_text(encoding="utf8")
    if text.count(before) != 1:
        raise ValueError(f"stale or ambiguous hook in {file}: {before}")
    file.write_text(text.replace(before, after), encoding="utf8")


def timers(tree, profile):
    """Only one save timer in ordinary builds. Nested profile spans are NOT additive."""
    src = tree / "core/src"
    labels = []

    def span(module, label, start, end=None):
        file = src / f"{module}.rs"
        text = file.read_text()
        i = text.index(start)
        stop = end or start
        piece = text[i:text.index(stop, i) + len(stop)]
        replace(file, piece, f"let probe_{label} = std::time::Instant::now(); {piece}\n"
                f"crate::measure({len(labels)}, probe_{label}.elapsed().as_nanos() as u64);")
        labels.append(label)

    span("sim", "save", 'self.store.meta_set("now", &chunk_end.0.to_string())?;', 'self.store.commit()?;')
    if profile:
        span("sim", "monthly", "self.month_start(task.at)?;")
        span("sim", "reflect", "self.reflect(task.at, task.id, reason)?;")
        span("sim", "context", "let view = self.reflection_view(id, t, reason);")
        span("sim", "mock", "let (mut resp,mut source) = if let Some(c)=&player",
             "mind.reflect_with_source(&self.store, &req)?};")
        span("sim", "initiative", "crate::initiative_runtime::offline(&self.world, &req.view, t, &mut resp);")
        span("sim", "resolve", "let mut actions = {", "&context)?\n            };")
        span("sim", "append", "self.store.append(t, &ev)?;")
        span("sim", "apply", "self.world.apply(t, &ev);")
        span("world", "nearby", "let mut nearby: Vec<NearbyView>", "nearby.truncate(8);")
        span("world", "feed", "let cutoff = now.plus_days(-21);", "trending: true });\n        }")
        span("world", "orders", "let society = self.society.view(self, id, now, false);")
    with (src / "lib.rs").open("a") as stream:
        stream.write("""
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
static TOTALS: [(AtomicU64, AtomicU64); 16] = [const { (AtomicU64::new(0),AtomicU64::new(0)) };16];
fn measure(slot: usize, elapsed: u64) {
    TOTALS[slot].0.fetch_add(1, Relaxed);
    TOTALS[slot].1.fetch_add(elapsed, Relaxed);
}
pub fn collect_timings() -> serde_json::Value {
    let mut values = serde_json::Map::new();
    for (slot, name) in NAMES.iter().enumerate() {
        values.insert(name.to_string(), serde_json::json!([TOTALS[slot].0.swap(0, Relaxed), TOTALS[slot].1.swap(0, Relaxed)]));
    }
    values.into()
}
""".replace("NAMES", str(labels).replace("'", '"')))


DESKTOP = {"stock": (), "wake": ("latency",), "combined": ("b", "latency")}


def apply(tree, patch):
    sp.run(["git", "apply", "--whitespace=error", LAB / (patch + ".patch")], cwd=tree, check=True)


def prepare(tree, variant):
    if sp.run(["git", "rev-parse", "--show-toplevel"], cwd=tree, capture_output=True).returncode == 0:
        raise ValueError("use a scratch directory outside any Git working tree")
    # No modified user sources, generated saves, model files or mutable dependencies.
    files = ["Cargo.toml", "Cargo.lock", "core", "server", "app", "lab/idea_diversity",
             "lab/fork_lab", "lab/study-v1.json", "lab/initiatives/weights.json", "lab/fixtures.json",
             "data/world/kyiv-2019", "data/world/migration.toml", "data/world/start_cities.toml",
             "data/world/cities", "data/initiative-needs/needs.jsonl", "data/initiative-needs-atlas/needs.jsonl"]
    archive = sp.check_output(["git", "archive", BASE, *files], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(tree, filter="data")
    if variant in DESKTOP:
        # No test hooks and no limit changes in the Desktop experiment.
        for patch in DESKTOP[variant]:
            apply(tree, patch)
        return
    example = tree / "core/examples/scale_bench.rs"
    # This validator exists ONLY in the private core used by the experiment.
    replace(tree / "core/src/studio.rs", "MAX_FOUNDERS: usize = 1_000;", "MAX_FOUNDERS: usize = 3_000;")
    replace(example, "range(1..=1000)", "range(1..=3000)")
    replace(example, "Sim::open(", "Sim::open_saved(")
    replace(example, '"mortality": digest', '''"obligations": digest((&w.society, &w.projects, &w.agendas,
                    &w.businesses, &w.paths, &w.pilots, &w.initiative_plans))?,
        "mortality": digest''')
    replace(example, "sim.chunk_days = Some(7);", "aiworld_core::collect_timings(); sim.chunk_days = Some(1);")
    # Preserve one row per completed day, full audits only on days 1, 7 and 31.
    replace(example, "[1, 31, a.days]", "[1, 7, 31, a.days]")
    replace(example, "day + 7", "day + 1")
    replace(example, "if day == stop || peak_bytes > a.budget_mib << 20 {",
            '''{
            let state53 = if day == stop { state(&sim)? } else { Value::Null };''')
    replace(example, '"state":state(&sim)?})\n            );',
            '"state":state53,"timers":aiworld_core::collect_timings()})\n            );')
    replace(example, "let init_us = before.elapsed().as_micros();",
            """let init_us = before.elapsed().as_micros();
    // Deliberately a *linear exact* lookup in the engine, not Desktop fuzzy search.
    let mut scans = Vec::new();
    if a.reopen {
        let people = &sim.world.residents;
        for i in 0..20 {
            let id = 1 + i * (people.len() as u32 - 1) / 19;
            let name = people[&id].name.clone();
            let tick = Instant::now();
            let matches: Vec<_> = people.values().filter(|r| r.name == name).map(|r| r.id).collect();
            scans.push(tick.elapsed().as_nanos());
            ensure!(matches.contains(&id), "failed name search");
        }
    }""")
    replace(example, '"us":init_us,', '"us":init_us,"scan_ns":scans,')
    timers(tree, variant == "profile")
    if variant not in ("a", "profile"):
        apply(tree, variant)


ENGINE = ("same_seed", "stop_and_resume", "fork_continues", "replay_from_recorded",
          "replay_miss", "refuses_to_run_on_changed_data", "same_district", "residents_see",
          "agenda_", "memory_lookup", "casting_gives", "asking_ahead", "social_life_and_business")


def engine_cases(tree, filters=ENGINE):
    # libtest silently accepts filters matching no cases; fail before accepting a green run.
    import re
    names = re.findall(r"(?m)^#\[test\]\s+fn (\w+)\(\)", (tree / "core/tests/engine.rs").read_text())
    for word in filters:
        if not any(word in name for name in names):
            raise ValueError(f"no applicable engine test: {word}")
    return [name for name in names if any(word in name for word in filters)]


def build(out, variant, test=False):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tree = Path(tmp)
        prepare(tree, variant)
        target = Path(os.environ.get("CARGO_TARGET_DIR", out / "target")).resolve()
        env = dict(os.environ, CARGO_PROFILE_RELEASE_LTO="off", CARGO_PROFILE_RELEASE_CODEGEN_UNITS="16",
                   CARGO_TARGET_DIR=str(target))
        def cargo(action, *flags):
            sp.run(["cargo", action, "--locked", "--release", *flags], cwd=tree, env=env, check=True)

        desktop = variant in DESKTOP
        dest = "AIWorld" if desktop else "examples/scale_bench"
        flags = ["-p", "aiworld-app", "--bin", "AIWorld"] if desktop else ["-p", "aiworld-core", "--example", "scale_bench"]
        if test:
            shutil.copy2(LAB / "oracle.rs", tree / "core/examples/oracle53.rs")
            flags.extend(["-p", "aiworld-core", "--example", "oracle53"])
        cargo("build", *flags)
        if test:
            sp.run([target / "release/examples/oracle53"], cwd=ROOT, check=True)
            if variant in ("b", "c", "combined"):
                # Run affected contracts sequentially. Unrelated multiyear
                # simulations in parallel could exhaust a small tmpfs.
                extra = ("-p", "aiworld-app") if desktop else ()
                cargo("test", "-p", "aiworld-core", *extra, "--test", "engine", "--",
                      "--test-threads=1", "--exact", *engine_cases(tree))
            if desktop:
                # Server integration tests use the pack through CARGO_MANIFEST_DIR.
                cargo("test", "-p", "aiworld-server", "--test", "api", "--", "--test-threads=1")
        shutil.copy2(target / "release" / dest, out / variant)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("variants", nargs="+", choices=["a", "profile", "b", "c", *DESKTOP])
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    for name in args.variants:
        build(args.out.resolve(), name, args.test)
