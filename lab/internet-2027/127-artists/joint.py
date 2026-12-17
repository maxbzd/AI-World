"""#127: compile two pinned boundaries in a throw-away copy, never merge.
Run from repository root after fetching the two SHAs given below.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

CAREERS = "a67d572b7c1c6b1401c8018062c900ddcab277f7"
LIBRARY = "bf4ae7232d5b95d4fd15c5825f887fa0f31043e6"
BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
LAB = Path(__file__).resolve().parent


def git(*args):
    return subprocess.check_output(["git", *args]).decode()


def source(pin, path):
    return git("show", pin + ":core/src/" + path)


def add_once(file, anchor, text):
    old = file.read_text()
    if old.count(anchor) != 1:
        raise ValueError((file, anchor))
    file.write_text(old.replace(anchor, text + anchor))


def temporary(root):
    # Only the current workspace sources needed to build the target.
    for name in ["Cargo.toml", "Cargo.lock", "app/Cargo.toml", "app/build.rs", "server/Cargo.toml", "lab/study-v1.json",
                 "lab/fixtures.json", "lab/initiatives/weights.json",
                 "data/world/start_cities.toml", "data/world/migration.toml"]:
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(name, dest)
    for folder in ["core", "data/world/kyiv-2019", "data/initiative-needs", "data/initiative-needs-atlas",
                   "lab/idea_diversity", "server/src", "app/src"]:
        if Path(folder).exists():
            shutil.copytree(folder, root / folder, ignore=shutil.ignore_patterns("target"))
    src = root / "core/src"
    for name in ["lib.rs", "events.rs", "replay.rs", "sim.rs", "store.rs", "studio.rs", "world.rs"]:
        # A repeated Rust line may cease to be unique after one edit. Map
        # positions against the unmodified base, never the evolving output.
        import difflib
        base = source(BASE, name).splitlines(True)
        donor = source(LIBRARY, name).splitlines(True)
        current = (src / name).read_text().splitlines(True)
        if current == base:
            (src / name).write_text("".join(donor))
            continue
        # All overlapping files for these two pins have insertions only.
        # The source-side coordinates delimit exact gaps between base lines.
        # Reject any unexpected replacement or deletion.
        additions = {}
        for edited in (donor, current):
            matcher = difflib.SequenceMatcher(None, base, edited, autojunk=False)
            for tag, i, j, a, b in matcher.get_opcodes():
                if tag == "equal":
                    continue
                if tag != "insert" or i != j:
                    raise ValueError(("unexpected overlap", name, i))
                additions.setdefault(i, []).extend(edited[a:b])
        merged = []
        for i in range(len(base)+1):
            merged.extend(additions.get(i, []))
            merged.extend(base[i:i+1])
        (src / name).write_text("".join(merged))
    (src / "library").mkdir()
    for name in ["mod.rs", "media.rs", "view.rs", "journal.rs"]:
        (src / "library" / name).write_text(source(LIBRARY, "library/" + name))
    # #67 was built on a different branch. Include the literal contract,
    # Book::apply, transaction movement, Delta and wallet dispatch. NOT its
    # unrelated profession generator, classifier, tick scheduler or UI.
    careers = source(CAREERS, "vocation/careers.rs")
    world = source(CAREERS, "world.rs")
    model = source(CAREERS, "model.rs")
    def between(body, start, end):
        i = body.index(start)
        return body[i:body.index(end, i)]
    body = "use crate::{model::*,time::SimTime,world::Resident};\n"
    body += between(careers, "use serde::", "pub const UNPAID:")
    body += between(careers, "const DEADLINE:", "const BUFFER:")
    body += between(careers, "#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]\npub struct Terms",
                    "    // The timestamp is the actual deadline") + "}\n"
    body += between(careers, "fn movement(", "fn delta(")
    (src / "vocation").mkdir()
    (src / "vocation/careers.rs").write_text(body)
    add_once(src / "lib.rs", "pub mod world;", "pub mod vocation { pub mod careers; }\n")
    add_once(src / "model.rs", "    Cash { amount: i64 },", between(model, "    Career { record:", "    Cash { amount: i64 },"))
    add_once(src / "world.rs", "    pub paths:", between(world, "    pub careers:", "    pub paths:"))
    add_once(src / "world.rs", "        if let Delta::Life { record } = d {",
             between(world, "        if let Delta::Career { record } = d {", "        if let Delta::Life { record } = d {"))
    tests = root / "core/tests"
    (tests / "joint127.rs").write_text((tests / "artists127.rs").read_text() + "\n" + (LAB / "joint.rs").read_text())


def test(root):
    subprocess.run(["cargo", "test", "--locked", "-p", "aiworld-core", "--test", "joint127",
                    "joint_", "--", "--nocapture", "--test-threads=1"], cwd=root, check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="artists-joint-") as name:
        temporary(Path(name))
        test(Path(name))
