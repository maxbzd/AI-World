"""Only run tests in a new temporary tree on the exact pinned source files."""
import os
from pathlib import Path
import subprocess
import tempfile

LAB = Path("lab/internet-2027/141-checkout")
PINS = {"forms": "629942d6b9386981436a26f289062fc33abdef95",
        "stores": "9cf054ed6edcf5659b41ac1789a765df1530bb5f",
        "payments": "621075a75045b7c4e18a3e5f7737c296ef1c34c4"}


def get(*args):
    return subprocess.check_output(["git", *args])


def edit(relative, anchor, replacement):
    p = work / "core/src" / relative
    data = p.read_text()
    assert data.count(anchor) == 1, (relative, anchor)
    p.write_text(data.replace(anchor, replacement))


def before(path, anchor, addition):
    edit(path, anchor, addition + "\n" + anchor)


def overlay():
    for name, sha in PINS.items():
        for path in get("ls-tree", "-r", "--name-only", sha, f"core/src/{name}").decode().splitlines():
            dest = work / path
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(get("show", f"{sha}:{path}"))
        before("lib.rs", "pub mod checkout;", f"pub mod {name};")
    for event, tag, module, ty in [("Stores", "stores", "stores", "Index"),
                                   ("SiteForm", "site_form", "forms", "Forms"),
                                   ("Payment", "payment", "payments", "Index")]:
        before("events.rs", "    Checkout { record:", f"    {event} {{ record: Box<crate::{module}::Record> }},")
        before("events.rs", '            Event::Checkout { .. } => "checkout",',
               f'            Event::{event} {{ .. }} => "{tag}",')
        before("events.rs", "            Event::Checkout { .. } |",
               f"            Event::{event} {{ .. }} => None,")
        before("world.rs", "    pub(crate) checkout:", f"    pub(crate) {module}: crate::{module}::{ty},")
        before("world.rs", "        let original = if self.checkout.is_empty()",
               f'        let original = if self.{module}.is_empty() {{ original }} else {{ mix(original, fnv1a(&serde_json::to_vec(&self.{module}).unwrap())) }};')
    for event, name in [("Stores", "stores"), ("SiteForm", "forms")]:
        before("store.rs", "    pub(crate) fn checkout_connection",
               f'    pub(crate) fn {name}_connection(&self) -> Result<&Connection> {{ self.checkout_connection() }}')
        before("replay.rs", "            Event::Checkout { record } =>",
               f'            Event::{event} {{ record }} => record.check(world, seq, at)?,')
        before("sim.rs", "            if let Event::Checkout",
               f'            if let Event::{event} {{ record }} = &ev {{ record.check(&sim.world, seq, t)?; }}')
    before("store.rs", "    pub(crate) fn checkout_connection",
           "    pub(crate) fn payment_db(&self) -> &Connection { &self.conn }")
    before("store.rs", "            visit(row.get(2)?, t, ev)?;", """
            if matches!(ev, Event::SiteForm { .. } | Event::Payment { .. } | Event::Stores { .. }) ||
                  matches!(row.get_ref(3)?.as_str()?, "site_form" | "payment" | "stores") {
                anyhow::ensure!(row.get_ref(3)?.as_str()? == ev.kind() && row.get::<_,Option<i64>>(4)?.is_none(),"wrong index");
            }""")
    before("replay.rs", "        world.apply(at, ev);", "        crate::payments::check(world, seq, at, ev)?;")
    before("sim.rs", "            sim.world.apply(t, &ev);", "            crate::payments::check(&sim.world, seq, t, &ev)?;")
    before("sim.rs", "        if let Some(check) = check {", "        crate::payments::verify(sim.store.payment_db(), &sim.world)?;")
    before("world.rs", "            Event::Checkout { record } => {", """
            Event::Stores { record } => {
                if record.check(self, self.journal_revision + 1, t).is_err() {return}
                for change in record.apply(self,t) { self.apply_delta(t,record.actor(),&change); }
            }
            Event::SiteForm { record } => {
                if record.check(self, self.journal_revision + 1, t).is_err() {return}
                record.project(self,t);
            }
            Event::Payment { record } => {
                if crate::payments::check(self,self.journal_revision+1,t,ev).is_err(){return}
                crate::payments::apply(self,record);
            }""")
    # Do not silently trust a quote on the other write paths. An existing
    # auction winner's unit is already deducted by Lot::free().
    before("stores/mod.rs", "        if matches!(r.action, Action::Withdraw) {", """
        let held=w.checkout_reserved(&r.world_id, r.target.unwrap(), at).ok_or(Reason::Unavailable)?;
        let needs_free=match r.action {
           Action::Buy {service_key,..}=>service_key!=Channel::Ebay,
           Action::Bid{..}=>!lot.held(at.0),
           _=>false,
        };
        if held>0 && (matches!(r.action,Action::Withdraw) || (needs_free && held>=lot.free(at.0))){
            return Err(Reason::Reserved)
        }""")
    edit("stores/view.rs","available: l.free(t),",
         "available: l.free(t).saturating_sub(w.checkout_reserved(world_id,lot_id,w.now).unwrap_or(u16::MAX)),")
    before("forms/mod.rs","                if e.cancelled_seq.is_some() {","""
                if w.checkout_holds_form(&c.world_id,*submission_id,at)!=Some(false){return Err(Reason::Busy)}""")
    # Separate read-only adapters access each index within its own module.
    for name in ["stores","forms"]:
        with (work / f"core/src/{name}/mod.rs").open("a") as file:
            file.write("\n"+(work / LAB / f"{name}.rs").read_text())
    with (work / LAB / "tests.rs").open("a") as file:
        file.write('\n#[path="joint.rs"]\nmod joint;\n')


with tempfile.TemporaryDirectory(prefix="aiworld-141-") as temp:
    work = Path(temp)
    archive = work / "checkout.tar"
    get("archive", "--output", str(archive), "HEAD", "core", "app/Cargo.toml", "app/src/main.rs",
        "server/Cargo.toml", "server/src/main.rs", "Cargo.lock", "Cargo.toml", str(LAB),
        "lab/world-v6/80-social", "lab/idea_diversity", "lab/initiatives/weights.json",
        "lab/fixtures.json", "lab/study-v1.json", "data/world/kyiv-2019", "data/world/cities",
        "data/world/start_cities.toml", "data/world/migration.toml", "data/initiative-needs",
        "data/initiative-needs-atlas")
    subprocess.run(["tar","-xf",archive,"-C",work],check=True)
    overlay()
    for seed in os.environ.get("CART_SEEDS", "141001").split(","):
        print("RUN", int(seed), flush=True)
        result = subprocess.run(
            ["cargo", "test", "--locked", "--offline", "-p", "aiworld-core", "--test", "checkout141",
             "checks::joint::", "--", "--nocapture", "--test-threads=1"],
            cwd=work, env={**os.environ, "AIWORLD_SOCIAL": "OFF", "CART_SEED": seed}, text=True, stdout=subprocess.PIPE,
        )
        log = result.stdout
        print(log, flush=True)
        result.check_returncode()
        assert "3 passed; 0 failed" in log and log.count("JOINT {") == 1
