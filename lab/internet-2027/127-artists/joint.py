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
    for name in ["Cargo.toml", "Cargo.lock", "app/Cargo.toml", "server/Cargo.toml", "lab/study-v1.json",
                 "lab/fixtures.json", "lab/initiatives/weights.json"]:
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(name, dest)
    for folder in ["core", "data/world/kyiv-2019", "data/initiative-needs", "data/initiative-needs-atlas",
                   "lab/idea_diversity", "server/src", "app/src"]:
        if Path(folder).exists():
            shutil.copytree(folder, root / folder, ignore=shutil.ignore_patterns("target"))
    src = root / "core/src"
    for name in ["lib.rs", "events.rs", "replay.rs", "sim.rs", "store.rs", "studio.rs", "world.rs"]:
        # Apply the individual changes from #105 against their exact parent.
        # Failing an anchor is a real conflict, not grounds to skip a check.
        import difflib
        base = source(BASE, name).splitlines(True)
        donor = source(LIBRARY, name).splitlines(True)
        out = (src / name).read_text()
        for tag, i, j, a, b in difflib.SequenceMatcher(None, base, donor, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            for width in range(1, 20):
                # The new ArtistsV1 case can immediately follow the anchor.
                for lo, hi in [(max(0, i - width), j), (i, j + width)]:
                    old = "".join(base[lo:hi])
                    if old and out.count(old) == 1:
                        new = "".join(base[lo:i] + donor[a:b] + base[j:hi])
                        out = out.replace(old, new)
                        break
                else:
                    continue
                break
            else:
                raise ValueError(("unresolved", name, i))
        (src / name).write_text(out)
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
