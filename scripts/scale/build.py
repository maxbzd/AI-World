"""Build the exact base, isolated probes and the checkout without modifying its sources."""
import io
import os
from pathlib import Path
import shutil
import subprocess as sp
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASE = "56a0733742d2a1481b63d71baadc3c40d54cdb50"
ENV = dict(os.environ, CARGO_PROFILE_RELEASE_LTO="false", CARGO_PROFILE_RELEASE_CODEGEN_UNITS="16",
           CARGO_TARGET_DIR=str(Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve()))


def replace(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise ValueError(f"ambiguous probe in {path}: {old}")
    path.write_text(text.replace(old, new))


# Timers installed ONLY into a scratch tree, never in either measured binary.
def profile(tree):
    src = tree / "core/src"
    example = tree / "core/examples/scale_bench.rs"
    labels = []

    def span(file, label, start, end=None):
        slot = len(labels)
        labels.append(label)
        path = src / f"{file}.rs"
        text = path.read_text()
        stop = text.index(end or start, text.index(start)) + len(end or start)
        old = text[text.index(start):stop]
        replace(path, old, f"let tick = std::time::Instant::now(); {old}\n"
                f"crate::cost({slot}, tick.elapsed().as_nanos() as u64);")

    span("world", "neighbors", "let mut nearby: Vec<NearbyView>", "nearby.truncate(8);")
    span("world", "posts", "let cutoff = now.plus_days(-21);", "trending: true });\n        }")
    span("sim", "recall", "view.recalled = agenda.recall(", "t);")
    span("sim", "queue_pop", "self.queue.pop();\n            self.world.now = task.at;")
    span("sim", "restore_clock_queue", "if let Some(now) = sim.store.meta_get", "sim.rebuild_queue();")
    sim = src / "sim.rs"
    source = sim.read_text()
    if source.count("self.queue.push(") != 13:
        raise ValueError("scheduler changed")
    sim.write_text(source.replace("self.queue.push(", "timed_push(&mut self.queue, ") + """
fn timed_push(queue: &mut BinaryHeap<Reverse<Task>>, task: Reverse<Task>) {
    let tick = std::time::Instant::now();
    queue.push(task);
    crate::cost(SLOT, tick.elapsed().as_nanos() as u64);
}
""".replace("SLOT", str(len(labels))))
    labels.append("queue_push")
    span("sim", "commit", "self.store.meta_set(\"now\", &chunk_end.0.to_string())?;", "self.store.commit()?;")
    span("sim", "apply", "self.world.apply(t, &ev);")
    span("sim", "replay_apply", "sim.world.apply(t, &ev);")
    store = src / "store.rs"
    replace(store, "serde_json::to_string(ev)?],", "payload],")
    replace(store, 'self.conn.execute(\n            "INSERT INTO events',
            'let payload = serde_json::to_string(ev)?;\n        self.conn.execute(\n            "INSERT INTO events')
    span("store", "serialize", "let payload = serde_json::to_string(ev)?;")
    span("store", "insert", 'self.conn.execute(\n            "INSERT INTO events', "payload],\n        )?;")
    span("store", "history", 'let mut st = self.conn.prepare("SELECT t, payload FROM events ORDER BY seq")?;',
         'context("corrupt event payload")?));\n        }')
    span("store", "decode", "out.push((SimTime(t), serde_json::from_str(&payload).context(\"corrupt event payload\")?));")

    # Activate the real Brain cache for the meter only; keep MockMind's decisions and name.
    replace(src / "mock.rs", "fn cacheable(&self) -> bool {\n        false",
            'fn cacheable(&self) -> bool {\n        std::env::var_os("SCALE_METER").is_some()')
    for label, token in [("requests", "let key = call_key(mind.name(), kind, &req_json);"),
                         ("hits", "return Ok((serde_json::from_str(&resp)?,served_by));")]:
        replace(src / "mind.rs", token, f"crate::cost({len(labels)},req_json.len() as u64); {token}")
        labels.append(label)
    with (src / "lib.rs").open("a") as f:
        f.write("""
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
static COST: [(AtomicU64, AtomicU64); 32] = [const { (AtomicU64::new(0), AtomicU64::new(0)) }; 32];
fn cost(index: usize, n: u64) {
    COST[index].0.fetch_add(1, Relaxed);
    COST[index].1.fetch_add(n, Relaxed);
}
pub fn dump_cost() -> serde_json::Value {
    let mut data = serde_json::Map::new();
    for (i, name) in LABELS.iter().enumerate() {
        data.insert(name.to_string(), serde_json::json!([COST[i].0.swap(0, Relaxed), COST[i].1.swap(0, Relaxed)]));
    }
    data.into()
}
""".replace("LABELS", str(labels).replace("'", '"')))
    replace(example, '"us":init_us,', '"us":init_us, "cost":aiworld_core::dump_cost(),')
    replace(example, '"us":elapsed.as_micros(),', '"us":elapsed.as_micros(), "cost":aiworld_core::dump_cost(),')


def build(name, output):
    with tempfile.TemporaryDirectory(prefix="scale-src-") as tmp:
        tree = Path(tmp)
        if name == "after":
            tree = ROOT
        else:
            data = sp.check_output(["git", "archive", BASE, "Cargo.toml", "Cargo.lock",
                                    "core", "app", "server"], cwd=ROOT)
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                archive.extractall(tree, filter="data")
            for folder in ["data", "lab"]:
                (tree / folder).symlink_to(ROOT / folder, target_is_directory=True)
            src = "core/examples/scale_bench.rs"
            shutil.copy(ROOT / src, tree / src)
            if name == "profile":
                profile(tree)
            elif name == "batch":
                batch(tree)
            elif name != "before":
                raise ValueError(name)
        sp.run(["cargo", "build", "--locked", "--release", "-p", "aiworld-core", "-p", "aiworld-server",
                "--example", "scale_bench", "--bin", "aiworld-server"], cwd=tree, env=ENV, check=True)
        target = Path(ENV["CARGO_TARGET_DIR"]) / "release"
        shutil.copy(target / "examples/scale_bench", output / name)
        shutil.copy(target / "aiworld-server", output / (name + "-server"))


def batch(tree):
    """Bounded deserialization with the same cursor and one consistent read snapshot."""
    store = tree / "core/src/store.rs"
    sim = tree / "core/src/sim.rs"
    head = "    pub fn load_events(&self)"
    replace(store, head, """
    pub(crate) fn batches(&self, mut visit: impl FnMut(SimTime, Event) -> Result<()>) -> Result<()> {
        let mut st = self.conn.prepare("SELECT t, payload FROM events ORDER BY seq")?;
        let mut rows = st.query([])?;
        let mut page = Vec::with_capacity(512);
        while let Some(row) = rows.next()? {
            let payload = row.get_ref(1)?.as_str()?;
            page.push((SimTime(row.get(0)?), serde_json::from_str(payload).context("corrupt event payload")?));
            if page.len() == 512 {
                for (t, ev) in page.drain(..) { visit(t, ev)?; }
            }
        }
        for (t, ev) in page { visit(t, ev)?; }
        Ok(())
    }

""" + head)
    replace(sim, "for (t, ev) in sim.store.load_events()? {", "sim.store.batches(|t, ev| {")
    replace(sim, "sim.world.apply(t, &ev);\n        }", "sim.world.apply(t, &ev);\n            Ok(())\n        })?;")
