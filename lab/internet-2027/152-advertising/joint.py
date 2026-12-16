"""Reconstruct the opt-in build on pinned dependencies. Never writes in a checkout."""
from pathlib import Path
import shutil
import subprocess
import sys

BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
ATTENTION = "999e8dddaae40769256a62ccea79f330ca9d4575"
PAYMENTS = "621075a75045b7c4e18a3e5f7737c296ef1c34c4"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def extract(tmp, rev, *paths):
    with subprocess.Popen(["git", "archive", rev, *paths], cwd=ROOT,
                          stdout=subprocess.PIPE) as process:
        subprocess.run(["tar", "-x", "-C", str(tmp)], stdin=process.stdout, check=True)
        if process.wait():
            raise RuntimeError("cannot read pinned Git objects")


def edit(file, pairs):
    source = file.read_text()
    for old, new in pairs:
        if source.count(old) != 1:
            raise ValueError(f"unexpected integration point in {file}: {old!r}")
        source = source.replace(old, new)
    file.write_text(source)


def build(out):
    for ref in (BASE, ATTENTION, PAYMENTS):
        git("cat-file", "-e", ref + "^{commit}")
    # Isolate the exact runtime of #142 and only the reader of #87; no
    # laboratory substitution, snapshots, or other branch changes in this PR.
    out.mkdir(parents=True, exist_ok=False)
    extract(out, PAYMENTS, ".cargo", "Cargo.lock", "Cargo.toml", "app/Cargo.toml", "app/src",
            "server", "core", "data", "lab/world-v6/80-social", "lab/idea_diversity",
            "lab/initiatives", "lab/study-v1.json", "lab/fixtures.json")
    extract(out, ATTENTION, "core/src/social/reading/attention.rs", "core/src/social/reading/attention")
    src = out / "core/src"
    shutil.copytree(ROOT / "core/src/advertising", src / "advertising")
    with (src / "advertising/mod.rs").open("a") as mod:
        mod.write("\npub mod live;\n")
    edit(src / "lib.rs", [("pub mod agenda;", "pub mod advertising;\npub mod agenda;")])
    edit(src / "social/reading.rs", [("const MAX_MINUTES:", "pub mod attention;\nconst MAX_MINUTES:")])
    edit(src / "events.rs", [
        ("pub enum Event {", "pub enum Event {\n    Advertising { record: Box<crate::advertising::live::Record> },"),
        ('Event::Payment { .. } => "payment",', 'Event::Advertising { .. } => "advertising",\n            Event::Payment { .. } => "payment",'),
        ("Event::Payment { .. } | Event::WorldCreated", "Event::Advertising { .. } | Event::Payment { .. } | Event::WorldCreated"),
    ])
    # Expose the existing planner and watermark to the in-crate coordinator,
    # never to a wire request. Block other writers using the reserved basis.
    edit(src / "payments/mod.rs", [
        ("    fn plan(&self,", "    pub(crate) fn plan(&self,"),
        ("impl Index {", """pub(crate) use commit::current as ad_current;
impl Index {
    pub(crate) fn ad_seal(&self) -> u64 { self.seal }"""),
    ])
    edit(src / "payments/commit.rs", [
        ("fn current(db:", "pub(crate) fn current(db:"),
        ("if self.active_world != cmd.world_id", "if crate::advertising::live::reserved(cmd) {return Err(Reason::Denied); }\n        if self.active_world != cmd.world_id"),
    ])
    # Apply on the existing journal clock. Check replay under both open modes.
    edit(src / "world.rs", [
        ("pub struct World {", "pub struct World {\n    pub advertising: crate::advertising::live::State,"),
        ("pub fn apply(&mut self, t: SimTime, ev: &Event) {", """pub fn apply(&mut self, t: SimTime, ev: &Event) {
        if crate::advertising::live::check(self, self.journal_revision + 1, t, ev).is_err() { return; }
        crate::advertising::live::apply(self, t, ev);"""),
        ("            Event::Payment { record } =>", "            Event::Advertising { .. } => {}\n            Event::Payment { record } =>"),
        ("let original = if self.payments.is_empty()", "let original = self.advertising.digest(original);\n        let original = if self.payments.is_empty()"),
    ])
    edit(src / "sim.rs", [
        ("crate::payments::check(&sim.world", "crate::advertising::live::check(&sim.world, seq, t, &ev)?;\n            crate::payments::check(&sim.world"),
        ("crate::payments::verify(sim.store", "crate::advertising::live::verify(sim.store.payment_db(), &sim.world)?;\n        crate::payments::verify(sim.store"),
        ("let amount = social::creator_income_minor(&self.pack.social, followers, recent, infl);",
         "let estimate = social::creator_income_minor(&self.pack.social, followers, recent, infl);\n            let amount = self.world.advertising.monthly(t,id,estimate);"),
    ])
    edit(src / "replay.rs", [("crate::payments::check(world", "crate::advertising::live::check(world, seq, at, ev)?;\n        crate::payments::check(world")])
    edit(src / "store.rs", [
        ('if matches!(event, Event::Payment { .. }) || row.get_ref(3)?.as_str()? == "payment" {',
         'if matches!(event, Event::Payment { .. } | Event::Advertising { .. }) || matches!(row.get_ref(3)?.as_str()?, "payment" | "advertising") {'),
    ])
    edit(out / "server/src/events_db.rs", [
        ('if kind == "payment" || payload.get("type").and_then(Value::as_str) == Some("payment") {',
         'if matches!(kind.as_str(), "payment" | "advertising") || matches!(payload.get("type").and_then(Value::as_str), Some("payment" | "advertising")) {'),
    ])
    with (out / "server/src/events_db.rs").open("a") as module:
        module.write((HERE / "redaction.rs").read_text())
    (out / "core/examples/ad152").mkdir()
    shutil.copy(HERE / "fault.rs", out / "core/examples/ad152/fault.rs")
    for name in ("run", "legacy"):
        path = HERE / f"{name}.rs"
        if path.exists():
            shutil.copy(path, out / f"core/examples/{name}152.rs")
    print(f"Joint core prepared at {out}\n#87: {ATTENTION}\n#142: {PAYMENTS}")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
