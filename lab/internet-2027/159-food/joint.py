"""Pinned, disposable core-only join. Run at the checkout root. Never edits the checkout."""
import pathlib
import shutil
import subprocess
import sys

DEL = "76a98adac3a6c7c9d20de8aca2e274a56f3745ae"
MAP = "ce126ced21b5078d9d2d308b770fe0b6c0a9305c"
LAB = pathlib.Path("lab/internet-2027/159-food")
out = pathlib.Path(sys.argv[1]).resolve()
assert not out.exists() and not out.is_relative_to(pathlib.Path.cwd())
out.mkdir()

# Only send this synthetic test its own source inputs, not saves, user profiles or build products.
for rel in ("Cargo.toml", "Cargo.lock", "server/Cargo.toml", "app/Cargo.toml", "core/Cargo.toml",
            "lab/study-v1.json", "lab/fixtures.json",
            "data/world/start_cities.toml", "data/world/migration.toml"):
    (out / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(rel, out / rel)
for rel in ("core/src", "server/src", "app/src", "lab/world-v6/80-social",
            "data/world/kyiv-2019", "data/world/cities", "data/initiative-needs",
            "data/initiative-needs-atlas", "data/taxonomy", "lab/idea_diversity", "lab/initiatives", LAB):
    shutil.copytree(rel, out / rel, ignore=shutil.ignore_patterns("__pycache__", "*.db", "*.sqlite"))

src = out / "core/src"


def pin(sha, path):
    return subprocess.check_output(["git", "show", f"{sha}:core/src/{path}"]).decode()


def update(path, before, after):
    p = src / path
    s = p.read_text()
    if s.count(before) != 1:
        raise RuntimeError(f"review temporary wiring: {path} {before}")
    p.write_text(s.replace(before, after))


def prefix(path, marker, add):
    update(path, marker, add + marker)


(src / "delivery").mkdir()
for name in ("delivery/mod.rs", "delivery/calendar.rs", "delivery/journal.rs"):
    (src / name).write_text(pin(DEL, name))
(src / "maps.rs").write_text(pin(MAP, "maps.rs"))
# Same dispatch points as the two PRs, with one common seq counter.
prefix("lib.rs", "pub mod food;", "pub mod delivery;\npub mod maps;\n")
prefix("events.rs", "    FoodV1 {", """    Delivery { record: Box<crate::delivery::Record> },
    MapV1 { entry: Box<crate::maps::Request> },
""")
prefix("events.rs", 'Event::FoodV1 { .. } => "food_v1",', '''Event::Delivery { .. } => "delivery",
            Event::MapV1 { .. } => "map_v1",
            ''')
prefix("events.rs", 'Event::FoodV1 { .. } |', 'Event::Delivery {..} | Event::MapV1 {..} | ')
prefix("replay.rs", "Event::FoodV1 { record } =>", "Event::Delivery {record}=>record.check(world,seq,at)?,\n            ")
prefix("sim.rs", '            if let Event::WorldCreated { pack_hash, pack, .. } = &ev {',
       '            if let Event::MapV1{entry}=&ev{crate::maps::validate(&sim.world,&sim.pack,t,seq,entry)?;}\n')
prefix("sim.rs", '            if let Event::FoodV1 { record } = &ev {\n                record.check(',
       '            if let Event::Delivery{record}=&ev{record.check(&sim.world,seq,t)?;}\n')
prefix("sim.rs", '        if let Some(check) = check {', '        sim.world.delivery.verify(&sim.store)?;\n')
prefix("sim.rs", '        self.store.begin()?;\n        self.emit(t, Event::ActionResolved',
       '        anyhow::ensure!(!self.world.delivery.blocks(id,t,actions.iter().map(|a|a.minutes).sum()),"В рейсе");\n')
maps_store = pin(MAP, "store.rs")
methods = maps_store[maps_store.index('    pub fn map_revision('):maps_store.index('    pub fn append(')]
prefix("store.rs", "    pub(crate) fn food_db(", methods +
       "    pub(crate) fn delivery_db(&self)->Result<&Connection>{self.food_db()}\n")
prefix("store.rs", "            let food = matches!(event, Event::FoodV1",
       """            let ship=matches!(event,Event::Delivery{..});
            anyhow::ensure!(ship==(row.get_ref(3)?.as_str()?=="delivery") && (!ship || row.get::<_,Option<i64>>(4)?.is_none()),"delivery index");
""")
prefix("studio.rs", "        self.world.food.drop_draft(",
       "        self.world.journal_revision=self.store.map_revision()?-roster.len() as i64;\n")
prefix("world.rs", "    pub food:", """    pub journal_revision:i64,
    pub(crate) delivery:crate::delivery::Book,
    pub maps:crate::maps::Places,
""")
prefix("world.rs", "        self.food.observe(t, ev);", "        self.journal_revision+=1;\n")
prefix("world.rs", "            Event::FoodV1 { record } =>", """            Event::Delivery {record}=>{
                if record.check(self,self.journal_revision+1,t).is_err(){return;}
                for (id,d) in record.apply(self){self.apply_delta(t,id,&d);}
            }
            Event::MapV1{entry}=>if let Some(b)=self.businesses.get(&entry.business){self.maps.apply(b,entry);},
""")
prefix("world.rs", "                // Raw projections can be built", "                self.delivery.action_time(*id,t,actions);\n")
prefix("world.rs", "            self.paths.entry(rid).or_default().apply(t, record);", """
            if matches!(record.as_ref(),crate::life::Change::Calendar{attended:true,..}) {
                self.delivery.occupied(rid,t.0.saturating_add(90));
            }
""")
update("world.rs","Some(message_wake_time(t, *to))","Some(self.delivery.after_trip(*to,message_wake_time(t,*to)))")
update("world.rs","Some(t.plus_minutes(5))","Some(self.delivery.after_trip(id,t.plus_minutes(5)))")
prefix("world.rs", "        let original = self.food.digest(original);",
       '        let original=if self.delivery.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.delivery).unwrap()))};\n')

# Local integration seam only. #143 issues a durable item; require and
# consume that exact item's receipt rather than granting an extra meal.
with (src / "delivery/mod.rs").open("a") as f:
    f.write("""
pub(crate) fn arrived(w:&World,order:i64,payment:i64,buyer:u32,t:SimTime)->Option<usize>{
    let p=w.delivery.parcels.get(&order)?;
    if p.order.payment_ref!=payment || p.order.buyer!=buyer || p.stage(t.0)!=Stage::Received
        || p.categories.len()!=1 || p.order.items.len()!=1 || p.order.items[0].quantity!=1
        || w.delivery.blocks(buyer,t,15){return None;}
    let mut same=w.residents.get(&buyer)?.items.iter().enumerate()
        .filter(|(_,i)|i.bought_at==SimTime(p.at)&&i.category==p.categories[0]);
    let index=same.next()?.0;
    same.next().is_none().then_some(index)
}
""")
prefix("food/mod.rs", '                    let (_, p) = o.paid.as_ref().context("Не оплачено")?;', """
                    let payment=o.paid.as_ref().and_then(|(_,p)|p.payment_ref).context("Не оплачено")?;
                    ensure!(crate::delivery::arrived(w,order,payment,id,t).is_some(),"Нет подтверждения выдачи");
""")
prefix("food/mod.rs", "        let book = &mut w.food;", """
        if let Action::Eat{order}=self.request.action {
            let id=self.request.actor;
            let i=crate::delivery::arrived(w,order,self.receipt.payment_ref.unwrap(),id,t).unwrap();
            w.residents.get_mut(&id).unwrap().items.remove(i);
        }
""")
with (out / LAB / "tests.rs").open("a") as f:
    f.write('\ninclude!("joint.rs");\n')
print("prepared", DEL, MAP, out)
