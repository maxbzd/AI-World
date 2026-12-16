"""Prepare only a disposable source tree. No merge, checkout or file replacement in the repository."""
from pathlib import Path
import io
import subprocess
import tarfile
import sys

BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
LIB = "bf4ae7232d5b95d4fd15c5825f887fa0f31043e6"
LAB = "lab/internet-2027/124-music"


def git(*args, repo="."):
    return subprocess.check_output(["git", "-C", repo, *args])


def extract(root, repo, sha, *paths):
    data = git("archive", sha, "--", *paths, repo=repo)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(root, filter="data")


def join(root, src):
    head = git("rev-parse", "HEAD").decode().strip()
    assert not git("status", "--porcelain", "--untracked-files=no")
    git("merge-base", "--is-ancestor", BASE, LIB, repo=src)
    root.mkdir()
    extract(root, ".", head, "Cargo.toml", "Cargo.lock", ".cargo", "app/Cargo.toml",
            "app/build.rs", "app/src", "server/Cargo.toml", "server/src", "core", LAB,
            "lab/world-v6/80-social/*.rs", "lab/fixtures.json", "lab/study-v1.json",
            "lab/idea_diversity/*.txt", "lab/initiatives/weights.json", "data/world/kyiv-2019",
            "data/world/cities", "data/world/migration.toml", "data/world/start_cities.toml",
            "data/initiative-needs", "data/initiative-needs-atlas")
    extract(root, src, LIB, "core/src/library", "core/tests/library105.rs", "lab/internet-2027/105-library/helpers.rs")
    for path in git("ls-tree", "-r", "--name-only", LIB, "core/src/library", repo=src).decode().splitlines():
        assert (root / path).read_bytes() == git("show", LIB + ":" + path, repo=src)

    def patch(name, part, replacement):
        path = root / "core/src" / (name + ".rs")
        data = path.read_text()
        assert data.count(part) == 1, (name, part, data.count(part))
        path.write_text(data.replace(part, replacement))

    # Shared seq and roster reset are already present. Register #105 once.
    patch("lib", "pub mod music;", "pub mod music;\npub mod library;")
    patch("events", "pub enum Event {", """pub enum Event {
    Library { record: Box<crate::library::Record> },""")
    patch("events", 'Event::Music { .. } => "music",', '''Event::Library { .. } => "library",
            Event::Music { .. } => "music",''')
    patch("events", 'Event::Music { .. } | Event::WorldCreated',
          'Event::Library { .. } | Event::Music { .. } | Event::WorldCreated')
    patch("world", "pub struct World {",
          "pub struct World {\n    pub(crate) library: crate::library::Library,")
    patch("world", "Event::Music { record } => record.apply(self, t),",
          """Event::Library { record } => {record.apply(self, t); crate::music::Music::recheck(self,t);},
            Event::Music { record } => record.apply(self, t),""")
    patch("world", "let original = if self.music.empty()", """let original = if self.library.is_empty() {
            original
        } else { mix(original, fnv1a(&serde_json::to_vec(&self.library).unwrap())) };
        let original = if self.music.empty()""")
    patch("store", "    pub(crate) fn music_connection(", """    pub(crate) fn library_connection(&self) -> Result<&Connection> {
        self.music_connection()
    }
    pub(crate) fn music_connection(""")
    patch("replay", "Event::Music { record } => record.check(world, seq, at)?,",
          """Event::Library { record } => record.check(world, seq, at)?,
            Event::Music { record } => record.check(world, seq, at)?,""")
    patch("sim", "            if let Event::Music { record } = &ev {",
          """            if let Event::Library { record } = &ev {
                record.check(&sim.world, seq, t)?;
            }
            if let Event::Music { record } = &ev {""")
    # Narrow bridge to #105's edition ACL at the EVENT minute (not today's).
    patch("library/mod", "impl Library {", """impl Library {
    pub(crate) fn licensed_song(&self, id:i64, version:u32, author:u32, work:u32) -> bool {
        self.entry(Key{id,version}).is_some_and(|(d,e)|
            d.author == author && e.permit == Permit::Reuse &&
            e.work_id == Some(work) && e.file.is_none())
    }""")
    patch("music/mod", """    // The base branch has no #105. Fail closed, including during replay.
    // The temporary joint build binds this call to its real edition/ACL.
    false""", """    _w.library.licensed_song(_doc.id, _doc.version, _artist, _song)""")
    (root / "core/tests/music124_joint.rs").write_bytes((root / LAB / "joint.rs").read_bytes())
    print(f"music={head} library={LIB} base={BASE}")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    join(Path(sys.argv[1]).resolve(), Path(sys.argv[2] if len(sys.argv) > 2 else ".").resolve())
