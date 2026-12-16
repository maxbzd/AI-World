"""Construct a disposable joint source tree, never checkout or edit the caller's branch."""
import shutil
import subprocess
import sys
from pathlib import Path

REGISTRY = "ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e"
ROOT = Path(__file__).resolve().parents[3]
LAB = Path("lab/internet-2027/100-addresses")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def prepare(out):
    assert git("rev-parse", REGISTRY + "^{commit}").decode().strip() == REGISTRY
    if out.is_relative_to(ROOT):
        raise ValueError("pass a new sibling directory outside the checkout")
    out.mkdir()
    for name in ("Cargo.toml", "Cargo.lock", "app/Cargo.toml", "server/Cargo.toml",
                 "lab/study-v1.json", "lab/fixtures.json", "lab/initiatives/weights.json",
                 "lab/idea_diversity/refinements.txt", "lab/idea_diversity/methods.txt",
                 "lab/idea_diversity/local.txt"):
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, out / name)
    for name in ("core", "server/src", "app/src", LAB, "data/world/kyiv-2019",
                 "data/initiative-needs", "data/initiative-needs-atlas", "data/world/cities"):
        shutil.copytree(ROOT / name, out / name)
    for name in ("migration.toml", "start_cities.toml"):
        shutil.copyfile(ROOT / "data/world" / name, out / "data/world" / name)
    for name in git("ls-tree", "-r", "--name-only", REGISTRY, "--", "core/src/registry",
                    "core/examples/registry92.rs", "lab/internet-2027/92-registry").decode().splitlines():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(git("show", f"{REGISTRY}:{name}"))

    def edit(name, before, after):
        p = out / name
        s = p.read_text(encoding="utf-8")
        if s.count(before) != 1:
            raise ValueError(f"unexpected hook in {name}: {before}")
        p.write_text(s.replace(before, after), encoding="utf-8")

    def insert(name, marker, addition):
        edit(name, marker, addition + "\n" + marker)

    def core(name, marker, addition):
        insert("core/src/" + name + ".rs", marker, addition)

    # #100 already has the one revision counter, changed studio and transaction guard.
    core("lib", "pub mod replay;", "pub mod registry;")
    core("events", "    Address { record:", "    Registry { record: Box<crate::registry::Record> },")
    core("events", '            Event::Address { .. } => "address",', '            Event::Registry { .. } => "registry",')
    core("events", "            Event::Address { .. } => None,", "            Event::Registry { .. } => None,")
    core("replay", "            Event::Address { record }", "            Event::Registry { record } => record.check(world, seq, at)?,")
    core("sim", "            if let Event::Address { record }", """            if let Event::Registry { record } = &ev {
                record.check(&sim.world, seq, t)?;
            }""")
    core("world", "    pub(crate) addresses:", "    pub(crate) registry: crate::registry::Registry,")
    core("world", "            Event::Address { record }", "            Event::Registry { record } => record.apply(self, t),")
    core("world", "        if self.pilots.is_empty() { return original; }", """        let original = if self.registry.is_empty() { original } else {
            mix(original, fnv1a(&serde_json::to_vec(&self.registry).expect("registry serializes")))
        };""")
    core("store", "    pub(crate) fn address_connection", "    pub(crate) fn registry_connection(&self) -> Result<&Connection> { self.address_connection() }")
    edit("core/src/registry/mod.rs", "if registry.names.contains_key(&name) || domains.len() >= 32 {",
         "if w.addresses.occupied(&name, at) || registry.names.contains_key(&name) || domains.len() >= 32 {")
    core("registry/mod", "mod journal;", "pub(crate) mod bridge;")
    shutil.copyfile(out / LAB / "bridge.rs", out / "core/src/registry/bridge.rs")
    edit("core/src/addresses/resources.rs", "pub(super) const CATALOG: Option<Catalog> = None;",
         """use crate::registry::bridge;
pub(super) const CATALOG: Option<Catalog> = Some(Catalog {
    permanent: bridge::permanent,
    published: bridge::published,
    reserved: bridge::reserved,
});""")
    edit("server/src/events_db.rs", "        let (kind, subject) = if kind == \"address\"",
         '''        let (kind, subject) = if kind == "registry" || payload.get("type").and_then(Value::as_str) == Some("registry") {
            payload = json!({"type":"registry"});
            ("registry".to_owned(), None)
        } else if kind == "address"''')
    (out / "core/examples/joint100.rs").write_text(
        '#[path="../../lab/internet-2027/100-addresses/run.rs"] mod path100;\n'
        'fn main()->anyhow::Result<()>{ path100::joint::run() }\n',encoding="utf-8")
    with (out / LAB / "run.rs").open("a", encoding="utf-8") as f:
        f.write('\n#[path="joint.rs"] pub mod joint;\n')
    print(f"Real registry {REGISTRY} + address hooks in {out}")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]).resolve())
