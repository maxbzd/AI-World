"""Build an isolated integration candidate from exact git objects, never merge.
Run at the root of the clean housing checkout. All edits are in NEW_DIR only.
The caller owns that extra worktree and runs cargo there.
"""
from pathlib import Path
import subprocess
import sys

PINS = {
    104:"301e55c94ed8b87bad9bcc0131b243a8e9abe7d8",
    142:"621075a75045b7c4e18a3e5f7737c296ef1c34c4",
    156:"ce126ced21b5078d9d2d308b770fe0b6c0a9305c",
}

def git(*args):
    return subprocess.check_output(["git", *args]).decode()

def source(n,file):
    return git("show",PINS[n]+":core/src/"+file)

def part(n,file,start,end):
    s=source(n,file)
    i=s.index(start)
    return s[i:s.index(end,i+len(start))]

def edit(file,old,new):
    p=out/file
    text=p.read_text()
    assert text.count(old)==1,(file,old)
    p.write_text(text.replace(old,new))

def add(file,before,fragment):
    edit(file,before,fragment+before)

assert len(sys.argv)==2 and not git("status","--porcelain")
for rev in PINS.values():
    assert git("rev-parse","--verify",rev+"^{commit}").strip()==rev
dest=Path(sys.argv[1]).resolve()
assert not dest.exists()
subprocess.run(["git","worktree","add","--detach",dest,"HEAD"],check=True)
out=dest/"core/src"
for n,folder in [(104,"forms"),(142,"payments"),(156,"maps.rs")]:
    paths=git("ls-tree","-r","--name-only",PINS[n],"--","core/src/"+folder).splitlines()
    assert paths
    for path in paths:
        target=dest/path
        assert not target.exists()
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes(subprocess.check_output(["git","show",PINS[n]+":"+path]))
    add("lib.rs","pub mod housing;","pub mod "+folder.split(".")[0]+";\n")
for n,variant in [(104,"SiteForm"),(142,"Payment"),(156,"MapV1")]:
    prefix="    "+variant+" {"
    decl=next(l for l in source(n,"events.rs").splitlines() if l.startswith(prefix))
    kind=next(l for l in source(n,"events.rs").splitlines() if l.strip().startswith("Event::"+variant+" { .. } => \""))
    add("events.rs","    HousingV1 {",decl+"\n")
    add("events.rs",'            Event::HousingV1 { .. } => "housing_v1",',kind+"\n")
    add("events.rs","            Event::HousingV1 { .. } |",f"            Event::{variant} {{ .. }} => None,\n")
    # Pull the exact projection, including provider-specific guard.
    event=source(n,"world.rs").split("            Event::"+variant+" {",1)[1]
    code="            Event::"+variant+" {"+event.split("\n            }",1)[0]+"\n            }\n"
    add("world.rs","            Event::HousingV1 { record }",code)

# One cursor, not three increments. #104's replace_draft already returns
# the exact header length used to seed it.
add("world.rs","    pub housing:", """    pub journal_revision: i64,
    pub(crate) forms: crate::forms::Forms,
    pub payments: crate::payments::Index,
    pub maps: crate::maps::Places,
""")
add("world.rs","        // Peaks of wealth", "        self.journal_revision += 1;\n")
for n,key in [(104,"forms"),(142,"payments")]:
    start="        let original = if self."+key+".is_empty()"
    add("world.rs","        let original = self.housing.fingerprint",part(n,"world.rs",start,"        if self.pilots.is_empty()"))
(out/"studio.rs").write_text(source(104,"studio.rs"))
(out/"store.rs").write_text(source(104,"store.rs"))
add("store.rs","    pub fn begin(&self)", "    pub(crate) fn payment_db(&self) -> &Connection { &self.conn }\n")
add("store.rs","    /// Only used inside",part(156,"store.rs","    pub fn map_revision(","    pub fn append("))
add("store.rs","            visit(row.get(2)?, t, ev)?;",'''            if matches!(ev, Event::Payment { .. } | Event::HousingV1 { .. }) ||
                matches!(row.get_ref(3)?.as_str()?, "payment" | "housing_v1") {
                anyhow::ensure!(row.get_ref(3)?.as_str()? == ev.kind() && row.get::<_, Option<u32>>(4)?.is_none());
            }
''')
add("replay.rs","        match ev {","        crate::payments::check(world, seq, at, ev)?;\n")
add("replay.rs","            Event::HousingV1 {","            Event::SiteForm { record } => record.check(world, seq, at)?,\n")
add("sim.rs","            if let Some(check) = &mut check {",'''            if let Event::MapV1 { entry } = &ev {crate::maps::validate(&sim.world,&sim.pack,t,seq,entry)?;}
''')
add("sim.rs","            if let Event::HousingV1 { record } = &ev {",'''            if let Event::SiteForm { record } = &ev { record.check(&sim.world,seq,t)?; }
            crate::payments::check(&sim.world, seq, t, &ev)?;
''')
add("sim.rs","        sim.check_housing_snapshot()?;","        crate::payments::verify(sim.store.payment_db(), &sim.world)?;\n")
add("housing/desk.rs","        replay.apply(&mut w,",'''        if let Event::MapV1 { entry } = &ev {crate::maps::validate(&w,pack,SimTime(row.get(1)?),rev,entry)?;}
''')
add("housing/desk.rs","    replay.finish(&mut w)?;","    crate::payments::verify(c, &w)?;\n")
lab=dest/"lab/internet-2027/158-housing"
(dest/"core/tests/joint158.rs").write_bytes((lab/"joint.rs").read_bytes().replace(b'"fixture.rs"',b'"../../lab/internet-2027/158-housing/fixture.rs"'))
print("Temporary core only:",dest)
