"""Build only inside a disposable checkout; never merge a dependency into the PR."""
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

NEWS = "e82c8f0ff2d1786284b25c213dd29b0749ac262d"
SITE = "2ea6f52b3ceb0e9dc3ea063aa905c236d8b0559e"
LAB = Path("lab/internet-2027/111-press")


def read(pin, file):
    return sp.check_output(["git", "show", f"{pin}:{file}"]).decode()


def inject(root, file, source, replacement):
    p = root / file
    s = p.read_text()
    if s.count(source) != 1:
        raise ValueError(f"unexpected registration context in {file}: {source}")
    p.write_text(s.replace(source, replacement))


def mount(root):
    # The two source modules are taken byte-for-byte from their pinned commits.
    for pin, paths in [(NEWS, ["server/src/digest.rs", "server/src/digest/tests.rs"]),
                       (SITE, ["core/src/builder/mod.rs", "core/src/builder/view.rs",
                               "core/src/builder/journal.rs"])]:
        for file in paths:
            p = root / file
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(read(pin, file))

    # Resolve only registrations, deliberately retaining both projections.
    def before(file, at, block):
        inject(root, file, at, block + "\n" + at)

    before("core/src/lib.rs", "pub mod business;", "pub mod builder;")
    before("core/src/events.rs", "    PressV1 {", "    Builder { record: Box<crate::builder::Record> },")
    before("core/src/events.rs", '            Event::PressV1 { .. } => "press_v1",',
           '            Event::Builder { .. } => "builder",')
    before("core/src/events.rs", "            Event::PressV1 { .. } | Event::WorldCreated",
           "            Event::Builder { .. } => None,")
    before("core/src/sim.rs", "            if let Event::PressV1 { record } = &ev {",
           "            if let Event::Builder { record } = &ev { record.check(&sim.world, seq, t)?; }")
    before("core/src/replay.rs", "            Event::PressV1 { record }",
           "            Event::Builder { record } => record.check(world, seq, at)?,")
    store = read(SITE, "core/src/store.rs")
    before("core/src/store.rs", "    pub fn begin(&self)",
           store[store.index("    pub(crate) fn builder_connection"):store.index("    pub fn begin(&self)")])
    before("core/src/studio.rs", "        self.world.press.after_roster(kept);",
           "        self.world.journal_revision = kept;")
    w = "core/src/world.rs"
    before(w, "    pub(crate) press:", "    pub journal_revision: i64,\n    pub(crate) builder: crate::builder::Index,")
    before(w, "            Event::PressV1 { record } => record.apply(self, t),",
           "            Event::Builder { record } => record.apply(self, t),")
    before(w, "        // Peaks of wealth", "        self.journal_revision += 1;")
    world = read(SITE, w)
    before(w, "        let original = self.press.fold_digest(original);",
           world[world.index("        let original = if self.builder.is_empty()"):
                 world.index("        if self.pilots.is_empty() { return original; }")])
    server = "server/src/events_db.rs"
    inject(root, server, "fn open(db:", "pub(super) fn open(db:")
    feed = read(SITE, server)
    inject(root, server, "        public_effects(&mut payload);\n        out.push(json!",
           feed[feed.index("        // Neither a private edit"):feed.index("        out.push(json!")] + "        out.push(json!")
    before("server/src/lib.rs", "mod events_db;", "#[cfg(test)] mod digest;\n#[cfg(test)] mod press_joint;")
    shutil.copyfile(root / LAB / "joint.rs", root / "server/src/press_joint.rs")


if __name__ == "__main__":
    print("selected", sp.check_output(["git", "rev-parse", "HEAD"]).decode().strip(), NEWS, SITE, flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with sp.Popen(["git", "archive", "HEAD", "Cargo.toml", "Cargo.lock", "app/Cargo.toml",
                       "core", "server", "data/world/kyiv-2019", "data/world/cities",
                       "data/world/migration.toml", "data/world/start_cities.toml",
                       "data/taxonomy", "data/initiative-needs", "data/initiative-needs-atlas",
                       "lab/idea_diversity", "lab/initiatives/weights.json",
                       "lab/study-v1.json", "lab/fixtures.json", "lab/world-v6/80-social/run.rs",
                       str(LAB)], stdout=sp.PIPE) as archive:
            sp.run(["tar", "-x", "-C", tmp], stdin=archive.stdout, check=True)
            if archive.wait():
                raise RuntimeError("git archive failed")
        mount(root)
        sp.run(["cargo", "test", "--locked", "-p", "aiworld-server", "--lib",
                "--", "--nocapture", "--test-threads=1"], cwd=root, check=True)
