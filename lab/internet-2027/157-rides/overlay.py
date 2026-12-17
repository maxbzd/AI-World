"""Recreate only the temporary acceptance surface, never modify the working tree."""
from pathlib import Path
import subprocess
import sys

ATT = "b99ff5819f25509c6d4db66ca18753ff99857859"
PAY = "621075a75045b7c4e18a3e5f7737c296ef1c34c4"
MAP = "ce126ced21b5078d9d2d308b770fe0b6c0a9305c"
BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
target = Path(sys.argv[1]).resolve()
if target.is_relative_to(Path.cwd().resolve()):
    raise ValueError("choose a path outside the source tree")
target.mkdir(exist_ok=False)
for sha in (BASE, ATT, PAY, MAP):
    subprocess.run(["git", "cat-file", "-e", sha + "^{tree}"], check=True)


def archive(ref, *paths):
    with subprocess.Popen(["git", "archive", ref, "--", *paths], stdout=subprocess.PIPE) as proc:
        subprocess.run(["tar", "-x", "-C", target], stdin=proc.stdout, check=True)
    assert proc.returncode == 0


archive("HEAD", "Cargo.toml", "Cargo.lock", "app/Cargo.toml", "app/src", "server/Cargo.toml",
        "server/src", "core", "data/taxonomy", "data/world/kyiv-2019", "data/world/cities",
        "data/world/migration.toml", "data/world/start_cities.toml", "lab/internet-2027/157-rides",
        "lab/world-v6/80-social", "lab/idea_diversity", "lab/initiatives", "lab/study-v1.json",
        "lab/fixtures.json", "data/initiative-needs", "data/initiative-needs-atlas")
for ref, path in [(ATT, "attention"), (PAY, "payments"), (MAP, "maps.rs")]:
    archive(ref, "core/src/" + path)
src = target / "core/src"


def edit(module, anchor, insert, n=1):
    path = src / (module + ".rs")
    text = path.read_text()
    assert text.count(anchor) >= n, (module, anchor)
    path.write_text(text.replace(anchor, insert, n))


edit("lib", "pub mod rides;", "pub mod rides;\npub mod maps;\npub mod attention;\npub mod payments;")
edit("events", "pub enum Event {", """pub enum Event {
    MapV1 { entry: Box<crate::maps::Request> },
    Attention { record: Box<crate::attention::Record> },
    Payment { record: Box<crate::payments::Record> },""")
edit("events", 'Event::RideV1 { .. } => "ride_v1",', """Event::RideV1 { .. } => "ride_v1",
            Event::MapV1 { .. } => "map_v1",
            Event::Attention { .. } => "attention",
            Event::Payment { .. } => "payment",""")
edit("events", "Event::RideV1 { .. } => None,", """Event::RideV1 { .. } | Event::MapV1 { .. } | Event::Payment { .. } => None,
            Event::Attention { record } => Some(record.intent.actor),""")

edit("world", "pub struct World {", """pub struct World {
    pub journal_revision: i64,
    pub maps: crate::maps::Places,
    pub attention: crate::attention::Timeline,
    pub payments: crate::payments::Index,""")
edit("world", "        self.rides.observe(t, ev);", """        if let Event::Attention { record } = ev
            && self.check_attention_record(t, self.attention.revision()+1, record).is_err() { return; }
        if let Event::Payment { .. } = ev
            && crate::payments::check(self, self.journal_revision+1, t, ev).is_err() {return;}
        self.attention.observe(t, ev);
        self.rides.observe(t, ev);""")
edit("world", "            Event::RideV1 { entry } =>", """            Event::MapV1 { entry } => {
                if let Some(b)=self.businesses.get(&entry.business){self.maps.apply(b,entry);}
            }
            Event::Attention { .. } => {}
            Event::Payment { record } => crate::payments::apply(self, record),
            Event::RideV1 { entry } =>""")
edit("world", "        // Peaks of wealth", "        self.journal_revision+=1;\n        // Peaks of wealth")
edit("world", "        let original = self.rides.digest(original);", """        let original = self.attention.digest(original);
        let original = if self.payments.is_empty() { original } else {
            mix(original,fnv1a(&serde_json::to_vec(&self.payments).unwrap()))
        };
        let original = self.rides.digest(original);""")
edit("studio", "        self.world.rides.revision = ride_retained;", """        self.world.rides.revision = ride_retained;
        self.world.attention = crate::attention::Timeline::from_draft_header(ride_retained);
        self.world.journal_revision = ride_retained;""")
edit("judge", "        if world.rides.busy(who, at) {", """        if world.attention.occupied(who, at) {
            let mut a = ResolvedAction::new(Primitive::Noop);
            a.note = "Это время уже занято в сети".into();
            return Ok(vec![a]);
        }
        if world.rides.busy(who, at) {""")
edit("sim", "!self.world.rides.busy(id, clock)", "!self.world.rides.busy(id, clock) && !self.world.attention.occupied(id, clock)", 2)
edit("sim", "        if t != self.world.now && self.world.rides.participated(id) {", """        if t < self.world.now && self.world.attention.last_slot(id, self.world.now).is_some() {
            bail!("Нельзя задним числом переписать занятость жителя");
        }
        if t != self.world.now && self.world.rides.participated(id) {""")
edit("sim", "        sim.store.visit_events(|seq, t, ev| {", """        sim.store.visit_events(|seq, t, ev| {
            if let Event::MapV1{entry}=&ev{crate::maps::validate(&sim.world,&sim.pack,t,seq,entry)?;}
            if let Event::Attention{record}=&ev{sim.world.check_attention_record(t,seq,record)?;}
            crate::payments::check(&sim.world, seq, t, &ev)?;""")
edit("sim", "        if let Some(check) = check {", """        crate::payments::verify(sim.store.payment_db(), &sim.world)?;
        if let Some(check) = check {""")
edit("store", "use crate::events::Event;", """#[path = "attention/commit.rs"]
mod attention_commit;
use crate::events::Event;""")
map_store = subprocess.check_output(["git", "show", MAP + ":core/src/store.rs"], text=True)
edit("store", "impl Store {", """impl Store {
    pub(crate) fn payment_db(&self) -> &Connection { &self.conn }
""" + map_store[map_store.index("    pub fn map_revision"):map_store.index("    pub fn append")])
edit("store", "            visit(row.get(2)?, t, event)?;", """            if (matches!(event, Event::Attention{..}|Event::Payment{..}) || matches!(kind,"payment"|"attention"))
                && (kind!=event.kind() || event.subject()!=row.get(4)?){bail!("index mismatch");}
            visit(row.get(2)?, t, event)?;""")
edit("store", "'living_costs','consumption')", "'living_costs','consumption','attention')")
with (target / "core/Cargo.toml").open("a") as out:
    out.write('\n[[example]]\nname="rides_joint157"\npath="../lab/internet-2027/157-rides/joint.rs"\n')
print(target)

