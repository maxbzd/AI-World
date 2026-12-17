#!/usr/bin/env python3
"""Construct an isolated, pinned interoperability experiment; never patch the checkout."""
from pathlib import Path
import shutil
import subprocess
import sys

SOCIAL = "a2cc4943e7a79b3207d872422760e954a6301959"
FORUM = "ad2deb362766ff6815abef93ae84196769064b6d"
LAB = "lab/internet-2027/166-moderation"
FILES = (".cargo Cargo.toml Cargo.lock core server app/src app/build.rs app/Cargo.toml "
         "data/world/kyiv-2019 data/world/cities data/taxonomy data/initiative-needs "
         "data/initiative-needs-atlas lab/idea_diversity lab/initiatives lab/world-v6/80-social "
         "lab/study-v1.json lab/fixtures.json data/world/start_cities.toml data/world/migration.toml")


def unpack(directory, commit, paths):
    data = subprocess.check_output(["git", "archive", commit, "--", *paths])
    subprocess.run(["tar", "-x", "-C", str(directory)], input=data, check=True)


def patch(directory, file, before, add):
    path = directory / "core/src" / (file + ".rs")
    text = path.read_text()
    if text.count(before) != 1:
        raise RuntimeError(f"registration changed in {file}")
    path.write_text(text.replace(before, add + before))


def prepare(d, rev):
    d.mkdir(exist_ok=False)
    unpack(d, rev, [*FILES.split(), LAB])
    unpack(d, SOCIAL, ["core/src/social/boundaries"])
    unpack(d, FORUM, ["core/src/forums"])
    patch(d, "social", "pub mod reading;", "pub mod boundaries;\n")
    patch(d, "lib", "pub mod moderation;", "pub mod forums;\n")
    patch(d, "events", "    Moderation { record:", "    Forum { record: Box<crate::forums::Record> },\n")
    patch(d, "events", '            Event::Moderation { .. } => "moderation_v1",',
          '            Event::Forum { .. } => "forum_v1",\n')
    patch(d, "events", "Event::Moderation { .. } => None", "Event::Forum { .. } | ")
    patch(d, "world", "    pub(crate) moderation:", "    pub forums: crate::forums::Forums,\n")
    patch(d, "world", "            Event::Moderation { record } =>",
          "            Event::Forum { record } => record.apply(self, t),\n")
    patch(d, "replay", "            Event::Moderation { record } =>",
          "            Event::Forum { record } => record.validate(world, seq, at)?,\n")
    patch(d, "sim", "            if let Event::Moderation { record }",
          "            if let Event::Forum { record } = &ev { record.validate(&sim.world, seq, t)?; }\n")
    store = subprocess.check_output(["git", "show", FORUM + ":core/src/store.rs"], text=True)
    prefix = "    pub fn event_counts("
    patch(d, "store", prefix, store[store.index("    /// A forum session"):store.index(prefix)])
    shutil.copyfile(d / LAB / "joint.rs", d / "core/examples/moderation166joint.rs")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("join.py NEW_DIRECTORY COMMITTED_REVISION")
    prepare(Path(sys.argv[1]).resolve(), sys.argv[2])
