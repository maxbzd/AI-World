"""Joint core rehearsal. Only disposable directories; no merge, push or real saves."""
import argparse
import re
from pathlib import Path
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILDER = "1dcf61eedc342431489bbd8a74a573050c7deeef"
LIBRARY = "bf4ae7232d5b95d4fd15c5825f887fa0f31043e6"


def unpack(folder, rev, *paths):
    with subprocess.Popen(["git", "archive", rev, *paths], cwd=ROOT,
                          stdout=subprocess.PIPE) as proc:
        with tarfile.open(mode="r|", fileobj=proc.stdout) as archive:
            archive.extractall(folder, filter="data")
        if proc.wait():
            raise RuntimeError(f"missing input: git fetch origin {rev}")


def assemble(folder, builder=BUILDER):
    if not re.fullmatch("[0-9a-f]{40}", builder):
        raise ValueError("pass the exact verified #102 commit")
    if builder != BUILDER:
        subprocess.run(["git", "merge-base", "--is-ancestor", BUILDER, builder], cwd=ROOT, check=True)

    unpack(folder, "HEAD", "Cargo.toml", "Cargo.lock", "core", "app/Cargo.toml", "app/src/main.rs",
           "server/Cargo.toml", "server/src/lib.rs", "data/world", "data/initiative-needs",
           "data/initiative-needs-atlas", "lab/initiatives/weights.json", "lab/study-v1.json",
           "lab/fixtures.json", "lab/idea_diversity", "lab/world-v6/80-social/run.rs")
    core = folder / "core/src"

    def add(file, marker, text):
        path = core / (file + ".rs")
        data = path.read_text()
        if marker not in data:
            raise RuntimeError(f"check registration in {file}: expected {marker}")
        path.write_text(data.replace(marker, text + marker, 1))

    def append(file, text):
        with (core / file / "mod.rs").open("a") as stream:
            stream.write(text)

    for rev, package, index in ((builder, "builder", "Index"), (LIBRARY, "library", "Library")):
        unpack(folder, rev, "core/src/"+package)
        variant = package.title()
        add("lib", "pub mod wiki;", f"pub mod {package};\n")
        add("events", "    Wiki {", f"    {variant} {{ record: Box<crate::{package}::Record> }},\n")
        add("events", '            Event::Wiki { .. } => "wiki",',
            f'            Event::{variant} {{ .. }} => "{package}",\n')
        add("events", "            Event::Wiki { .. } => None,",
            f"            Event::{variant} {{ .. }} => None,\n")
        add("world", "    pub(crate) wiki:",
            f"    pub(crate) {package}: crate::{package}::{index},\n")
        add("world", "            Event::Wiki { record }",
            f"            Event::{variant} {{ record }} => record.apply(self, t),\n")
        add("world", "        let original = if self.wiki.is_empty()",
            f'        let original = if self.{package}.is_empty() {{ original }} else {{ mix(original, fnv1a(&serde_json::to_vec(&self.{package}).unwrap())) }};\n')
        add("replay", "            Event::Wiki { record }",
            f"            Event::{variant} {{ record }} => record.check(world, seq, at)?,\n")
        add("sim", "            if let Event::Wiki",
            f"            if let Event::{variant} {{ record }} = &ev {{ record.check(&sim.world, seq, t)?; }}\n")
        add("store", "    pub(crate) fn wiki_connection",
            f"    pub(crate) fn {package}_connection(&self) -> Result<&Connection> {{ self.wiki_connection() }}\n")

    append("builder", r"""
pub(crate) fn wiki_open(w:&World,world_id:&str,s:crate::wiki::Source)->Option<(u32,i64,String)> {
    if !w.builder.belongs(world_id) { return None; }
    let dir = Directory {w,world_id,actor:None};
    let p=dir.open(&PageRef{world_id:world_id.into(),site_id:s.site_id? as u64,page_id:s.id as u64,version:Some(u64::from(s.version))})?;
    let text = p.content.blocks.iter().filter_map(|b|match b {
        Block::Text{text} | Block::Document{text,..}=>Some(text.as_str()), _=>None,
    }).collect::<Vec<_>>().join("\n");
    if text.is_empty(){return None;}
    // #102 after the consent revision: never infer a hidden author
    // from an old receipt, a public owner name or a contact block.
    let author: Option<u32> = p.author.into();
    Some((author?,p.at_minute,text))
}
""")
    append("library", r"""
pub(crate) fn wiki_open(w:&World,world_id:&str,s:crate::wiki::Source)->Option<(u32,i64,String)> {
    let shelf=Shelf{w,world_id,actor:None};
    let c=shelf.article(&Target{world_id:world_id.into(),kind:Kind::Document,id:s.id,version:s.version})?;
    Some((c.author,c.created_minute,c.note))
}
""")
    p = core / "wiki/mod.rs"
    s = p.read_text()
    # The R6 replay cursor is only finalized after the last event. For the
    # providers' ACLs, use the historical minute, never the final save date.
    p.write_text(s[:s.index("fn upstream(")] + """
fn upstream(w: &World, id: &str, at: SimTime, s: Source) -> Option<(u32, i64, String)> {
    let mut historical;
    let scoped=if w.now==at {w} else { historical=w.clone(); historical.now=at; &historical };
    match s.kind {
        Kind::Page=>crate::builder::wiki_open(scoped,id,s),
        Kind::Document=>crate::library::wiki_open(scoped,id,s),
        _=>None,
    }
}
""" + s[s.index("impl Lookup<'_>"):])
    consent = str(builder != BUILDER).lower()
    test = f"const CONSENT: bool = {consent};\n" + (HERE/"joint.rs").read_text()
    (folder/"core/tests/wiki_joint110.rs").write_text(test)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--consent-sha", default=BUILDER,
                        help="verified successor on #83 exposing DiscloseOwner")
    args = parser.parse_args()
    print("joint #102", args.consent_sha, "#105", LIBRARY, flush=True)
    with tempfile.TemporaryDirectory(prefix="wiki-joint-") as temp:
        folder = Path(temp)
        assemble(folder,args.consent_sha)
        subprocess.run(["cargo", "test", "--locked", "-p", "aiworld-core", "--test",
                        "wiki_joint110", "--", "--nocapture"], cwd=folder, check=True)
