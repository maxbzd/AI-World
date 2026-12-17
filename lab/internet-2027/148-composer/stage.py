"""Disposable, detached core-only wiring of exact dependency pins. Never run on a user's tree."""
import subprocess as sp
import sys
from pathlib import Path

F = "3d914c850b975f9204550f41f2304071871f098b"
B = "2ea6f52b3ceb0e9dc3ea063aa905c236d8b0559e"
A = "301e55c94ed8b87bad9bcc0131b243a8e9abe7d8"
src = Path("core/src")
lab = Path(__file__).resolve().parent


def git(*args):
    return sp.check_output(["git", *args])


def blob(pin, path):
    return git("show", pin + ":" + str(path))


def swap(path, old, new):
    p = src / (path + ".rs")
    s = p.read_text(encoding="utf8")
    if s.count(old) != 1:
        raise ValueError((path, old))
    p.write_text(s.replace(old, new), encoding="utf8")


def append(path, text):
    with (src / (path + ".rs")).open("a", encoding="utf8") as f:
        f.write("\n" + text + "\n")


if (sys.argv[1:] != ["--disposable"]
        or git("branch", "--show-current").strip()
        or git("status", "--porcelain").strip()
        or not Path(".git").is_file()
        or not lab.is_relative_to(Path.cwd())):
    sys.exit("Only a clean, detached, disposable worktree with --disposable")

for pin, name in [(F, "founders"), (B, "builder"), (A, "forms")]:
    folder = src / name
    paths = git("ls-tree", "-r", "--name-only", pin, str(folder)).decode().splitlines()
    if not paths or any(Path(p).parent != folder or not p.endswith(".rs") for p in paths):
        raise ValueError(name)
    folder.mkdir()
    for p in paths:
        Path(p).write_bytes(blob(pin, p))
    append("lib", f"pub mod {name};")

# Share the R6 journal watermark and the stricter form index validation.
for name in ("store", "studio"):
    p = src / (name + ".rs")
    p.write_bytes(blob(A, p))
append("store", '''
impl Store {
    pub(crate) fn builder_connection(&self) -> Result<&Connection> { self.forms_connection() }
    pub(crate) fn product_connection(&self) -> Result<&Connection> { self.forms_connection() }
}''')

# Preserve the #85 scheduler, journal fold and real create_work judge.
observe = "            composer.observe(&sim.world, seq, t, &ev)?;\n"
swap("sim", observe, "")
sp.run(["git", "apply", "--include=core/src/judge.rs", "--include=core/src/sim.rs",
        "--include=core/src/world.rs", "-"], check=True,
       input=blob(F, "lab/world-v7-social/85-founders/wiring.patch"))
swap("sim", "            sim.world.apply(t, &ev);", observe + """            if let Event::Builder {record} = &ev { record.check(&sim.world,seq,t)?; }
            if let Event::SiteForm {record} = &ev { record.check(&sim.world,seq,t)?; }
            sim.world.apply(t, &ev);""")
for ev, key, name in [("Product85", "product85", "founders"), ("Builder", "builder", "builder"),
                      ("SiteForm", "site_form", "forms")]:
    swap("events", "pub enum Event {",
         "pub enum Event {\n    " + ev + " { record: Box<crate::" + name + "::Record> },")
    swap("events", '            Event::ComposerV1 { .. } => "composer_v1",',
         '            Event::ComposerV1 { .. } => "composer_v1",\n            Event::'
         + ev + ' { .. } => "' + key + '",')
    swap("events", "            Event::ComposerV1 { .. } => None,",
         "            Event::ComposerV1 { .. } => None,\n            Event::" + ev + " { .. } => None,")
swap("replay", "        self.composer.observe(world, seq, at, ev)?;", """        crate::founders::validate(world, at, ev)?;
        if let Event::Builder {record} = ev { record.check(world,seq,at)?; }
        if let Event::SiteForm {record} = ev { record.check(world,seq,at)?; }
        self.composer.observe(world, seq, at, ev)?;""")
swap("world", "pub struct World {", """pub struct World {
    pub journal_revision: i64,
    pub(crate) builder: crate::builder::Index,
    pub(crate) forms: crate::forms::Forms,""")
swap("world", "            Event::ComposerV1 { .. } => {}", """            Event::ComposerV1 { .. } => {}
            Event::Builder { record } => record.apply(self, t),
            Event::SiteForm { record } => {
                if record.check(self, self.journal_revision+1, t).is_err() { return; }
                record.project(self,t);
            }""")
swap("world", "        // Peaks of wealth", "        self.journal_revision += 1;\n        // Peaks of wealth")
for ledger in ("builder", "forms"):
    swap("world", "        if self.pilots.is_empty()",
         "        let original = if self." + ledger + ".is_empty() { original } else {\n"
         "            mix(original, fnv1a(&serde_json::to_vec(&self." + ledger + ").unwrap()))\n"
         "        };\n        if self.pilots.is_empty()")

# Restrict the #104 seam to one supported case: a free application for a
# current, public, same-owner page. Not a replacement for the #96 policy.
append("builder/mod", """
pub(crate) fn application148(w:&World, world:&str, actor:u32, terms:&crate::forms::Terms, at:SimTime) -> bool {
    let Some(pin) = &terms.source else { return false };
    let Some(p) = w.builder.pages.get(&pin.page_id) else { return false };
    w.builder.belongs(world) && pin.world_id == world && p.site_id == pin.site_id
        && pin.version == p.version() && pin.owner_id == actor && actor == p.owner_id
        && matches!(terms.service, crate::forms::Service::Application{}) && terms.unit_minor == 0
        && p.public_edition(w,world,pin.version,at).is_some_and(|(e,_)|
            e.published_seq == pin.published_seq && terms.title == e.draft.content.title)
}""")
swap("forms/mod", """fn source_available(_: &World, _: &str, _: u32, terms: &Terms, _: SimTime) -> bool {
    terms.source.is_none()
}""", """fn source_available(w: &World, world: &str, actor: u32, terms: &Terms, at: SimTime) -> bool {
    terms.source.is_none() || crate::builder::application148(w, world, actor, terms, at)
}""")
append("founders/mod", """
pub fn world148(w:&World, id:&str) -> bool { w.founders.world_id.as_deref()==Some(id) }
""")
append("forms/mod", """
pub fn permits148(w:&World, world:&str, at:SimTime, pin:&crate::composer::Pin, owner:u32, viewer:u32, pledge:Option<i64>)->bool{
    let Some(scope) = w.forms.0.get(world) else {return false};
    let Some(p) = scope.pages.get(&pin.form_id) else {return false};
    let Some(link) = &p.terms.source else {return false};
    !p.closed && p.target.owner_id == owner && p.target.version == pin.form_version
        && p.target.world_id == world && p.terms.valid(at.0)
        && link.page_id == pin.page_id && link.site_id == pin.site_id
        && link.version == pin.page_version && link.published_seq == pin.published_seq
        && source_available(w,world,owner,&p.terms,at)
        && (viewer==owner || scope.entries.values().any(|e| e.actor==viewer && e.target == p.target
            && pledge.is_none_or(|seq|e.submission_id<seq) && e.cancelled_seq.is_none() && matches!(e.answer, Answer::Application{..})))
}""")
Path("core/tests/joint148.rs").write_bytes((lab / "joint.rs").read_bytes())
print("temporary linked inputs", F, B, A)
