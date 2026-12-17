"""Disposable composition of the pinned #68 policy, #104 and the current #133.
Run at repository root on a clean checkout. Does not modify the source tree.
Requires the two commit objects to have been fetched beforehand.
"""
from pathlib import Path
from shutil import copy, copytree, ignore_patterns
import argparse
import subprocess
import tempfile

R = "fcbfb5f47d3427d334651da644578e45bef1453d"
F = "301e55c94ed8b87bad9bcc0131b243a8e9abe7d8"
LAB = Path("lab/internet-2027/133-freelance")


def pinned(commit, name):
    return subprocess.check_output(["git", "show", commit + ":" + name])


def insert(path, marker, lines):
    data = path.read_text()
    assert data.count(marker) == 1, (path, marker)
    path.write_text(data.replace(marker, lines + marker))


def compose(root):
    for name in ["Cargo.toml", "Cargo.lock"]:
        copy(name, root / name)
    for name in [".cargo","app/src","core","server/src","data/world/kyiv-2019",
                 "data/initiative-needs", "data/initiative-needs-atlas"]:
        if Path(name).exists():
            copytree(name, root/name, copy_function=copy, ignore=ignore_patterns("target"))
    for name in ["app/Cargo.toml", "server/Cargo.toml", "lab/initiatives/weights.json",
                 "lab/study-v1.json", "lab/fixtures.json", "lab/idea_diversity/methods.txt",
                 "lab/idea_diversity/local.txt", "lab/idea_diversity/refinements.txt",
                 "data/world/migration.toml", "data/world/start_cities.toml",
                 "lab/world-v6/80-social/run.rs"]:
        (root/name).parent.mkdir(parents=True,exist_ok=True)
        copy(name, root/name)
    # Preserve R6 follow provenance: use #68's society and MockMind policy,
    # NOT its historical World, Model, Sim or Social files.
    for commit, paths in [
        (R,["core/src/society.rs","core/src/mock.rs","core/src/society/routine.rs",
            "core/src/society/routine/policy.rs","core/src/society/routine/tests.rs",
            "lab/world-v6/68-orders/trace.json"]),
        (F,["core/src/forms/"+f+".rs" for f in ["attach","journal","links","mod","view"]]
           + ["core/src/"+f+".rs" for f in ["lib","events","replay","world","store","sim","studio"]]
           + ["core/tests/forms104.rs", "lab/internet-2027/104-forms/measure.rs"])
    ]:
        for path in paths:
            dest = root / path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(pinned(commit,path))

    src=root/"core/src"

    # Copy the #133 registration lines from this checkout, not a second
    # implementation. #104 additionally increments World::journal_revision.
    def add(name, marker, first, last=None):
        local=(Path("core/src")/name).read_text()
        i=local.index(first)
        end=local.index(last,i) if last else local.index("\n",i)+1
        insert(src/name,marker,local[i:end])

    add("lib.rs","pub mod exchange;","pub mod freelance;")
    add("events.rs","    SiteForm { record:","    FreelanceV1 { record:")
    add("events.rs",'            Event::SiteForm { .. } => "site_form"',
        '            Event::FreelanceV1 { .. } => "freelance_v1"')
    add("events.rs","            Event::SiteForm { .. } => None",
        "            Event::FreelanceV1 { .. } => None")
    add("replay.rs","            Event::SiteForm { record } =>",
        "            Event::FreelanceV1 { record } =>","            Event::WorldCreated {")
    add("sim.rs","            if let Event::SiteForm { record } = &ev",
        "            if let Event::FreelanceV1 { record } = &ev",
        "            if let Event::ActionResolved { id, actions, .. } = &ev")
    add("world.rs","    pub(crate) forms:","    pub(crate) freelance:")
    add("world.rs","            Event::SiteForm { record } =>","            Event::FreelanceV1 { record } =>")
    add("world.rs","        if self.pilots.is_empty()","        let original = if self.freelance.is_empty()",
        "        if self.pilots.is_empty()")
    add("store.rs","            visit(row.get(2)?, t, ev)?;",
        "            let private = matches!(ev, Event::FreelanceV1","            visit(row.get(2)?, t, ev)?;")
    with (root/"core/tests/freelance133.rs").open("a") as suite:
        suite.write("\n"+(LAB/"joint.rs").read_text())


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--check-inputs",action="store_true")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="freelance133-joint-") as tmp:
        compose(Path(tmp))
        print("Inputs:", R,F,flush=True)
        if not args.check_inputs:
            subprocess.run(["cargo","test","--locked","-p","aiworld-core","--test","freelance133",
                            "--test","forms104","--","--test-threads=1","--nocapture"],cwd=tmp,check=True)
