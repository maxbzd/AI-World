"""Construct a throw-away core only. No changes to any checkout or branch."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import json

LAB = Path("lab/internet-2027/143-delivery")
PINS = {"stores": "9cf054ed6edcf5659b41ac1789a765df1530bb5f",
        "checkout": "a171671863ec61ada5fd961abea7bcbdfdd4014c",
        "payments": "621075a75045b7c4e18a3e5f7737c296ef1c34c4"}


def git(*args):
    return subprocess.check_output(["git", *args])


def replace(file, anchor, value):
    path = work / "core/src" / file
    body = path.read_text()
    if body.count(anchor) != 1:
        raise RuntimeError((file, anchor))
    path.write_text(body.replace(anchor, value))


def insert(file, anchor, value):
    replace(file, anchor, value + "\n" + anchor)


def append(file, s):
    with (work / file).open("a") as f:
        f.write("\n" + s + "\n")


def wire():
    for name, sha in PINS.items():
        module = "core/src/" + name
        paths = git("ls-tree", "-r", "--name-only", sha, module).decode().splitlines()
        if not paths:
            raise RuntimeError(f"no input at {sha}")
        for file in paths:
            dest = work / file
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(git("show", sha + ":" + file))
        insert("lib.rs", "pub mod delivery;", f"pub mod {name};")
    for event, tag, module, ty in (("Stores","stores","stores","Index"),
                                    ("Checkout","checkout","checkout","Book"),
                                    ("Payment","payment","payments","Index")):
        insert("events.rs", "    Delivery { record:", f"    {event} {{ record: Box<crate::{module}::Record> }},")
        insert("events.rs", '            Event::Delivery { .. } => "delivery",', f'            Event::{event} {{ .. }} => "{tag}",')
        insert("events.rs", "            Event::Delivery { .. } |", f"            Event::{event} {{ .. }} => None,")
        insert("world.rs", "    pub(crate) delivery:", f"    pub(crate) {module}: crate::{module}::{ty},")
        insert("world.rs", "        let original = if self.delivery.is_empty()",
               f"        let original = if self.{module}.is_empty() {{ original }} else {{ mix(original, fnv1a(&serde_json::to_vec(&self.{module}).unwrap())) }};")
    for name in ("checkout", "stores"):
        event = name.title()
        insert("replay.rs", "            Event::Delivery { record } =>",
               f"            Event::{event} {{ record }} => record.check(world, seq, at)?,")
        insert("sim.rs", "            if let Event::Delivery { record }",
               f"            if let Event::{event} {{ record }} = &ev {{ record.check(&sim.world, seq, t)?; }}")
        insert("store.rs", "    pub(crate) fn delivery_db",
               f"    pub(crate) fn {name}_connection(&self) -> Result<&Connection> {{ self.delivery_db() }}")
        append(f"core/src/{name}/mod.rs", (work / LAB / f"{name}.rs").read_text())
    insert("store.rs", "    pub(crate) fn delivery_db", "    pub(crate) fn payment_db(&self) -> &Connection { &self.conn }")
    insert("store.rs", "            visit(row.get(2)?, t, ev)?;", '''
            if matches!(ev,Event::Payment{..}|Event::Checkout{..}|Event::Stores{..}) ||
               matches!(row.get_ref(3)?.as_str()?,"payment"|"checkout"|"stores") {
                anyhow::ensure!(ev.kind()==row.get_ref(3)?.as_str()? && row.get::<_,Option<i64>>(4)?.is_none(),"wrong index");
            }''')
    insert("replay.rs", "        world.apply(at, ev);", "        crate::payments::check(world,seq,at,ev)?;")
    insert("sim.rs", "            sim.world.apply(t, &ev);", "            crate::payments::check(&sim.world,seq,t,&ev)?;")
    insert("sim.rs", "        sim.world.delivery.verify", """        sim.world.checkout.verify(&sim.store)?;
        crate::payments::verify(sim.store.payment_db(), &sim.world)?;""")
    insert("world.rs", "            Event::Delivery { record } => {", """
            Event::Checkout { record } => {
                if record.check(self,self.journal_revision+1,t).is_err(){return}
                self.checkout.project(record);
            }
            Event::Stores { record } => {
                if record.check(self,self.journal_revision+1,t).is_err(){return}
                for effect in record.apply(self,t) {self.apply_delta(t,record.actor(),&effect);}
            }
            Event::Payment { record } => {
                if crate::payments::check(self,self.journal_revision+1,t,ev).is_err(){return}
                crate::checkout::settle(self,record);
                crate::payments::apply(self,record);
            }""")
    # This coordinator only accepts a final Pay or a full Refund after cancellation.
    # The Payment row owns cash, allocation and closing the reservation atomically.
    insert("payments/mod.rs", "        let fee = t.fee_minor;", """
        if basis.kind=="order" && !crate::checkout::admissible(w,self,at) {return Err(Reason::Denied)}""")
    append("core/src/payments/mod.rs", """
impl Index {
    pub(crate) fn is_settled(&self,m:&crate::delivery::Manifest)->bool{
        self.scopes.get(&m.world_id).and_then(|s|s.positions.get(&format!("order:{}",m.order_id)))
            .is_some_and(|p|p.status==Status::Settled && p.transaction_id==m.payment_ref
                && p.terms.amount_minor==m.total_minor && p.refunded_minor==0)
    }
}""")
    append("core/src/delivery/mod.rs", """
impl Book {
    pub(crate) fn cancelled(&self,id:i64)->bool{
        self.parcels.get(&id).is_some_and(|p|p.action==Action::Cancel)
    }
}""")
    insert("checkout/mod.rs", "    Reserved,\n    Cancelled,", "    Paid,\n    Refunded,")
    insert("checkout/mod.rs", "    terms: Quote,\n    cancelled_seq: Option<i64>,", "    allocation:Option<d::Manifest>,\n    refunded:bool,")
    insert("checkout/mod.rs", "                        terms: (**quote).clone(),", "                        allocation:None,refunded:false,")
    insert("checkout/mod.rs", "        if self.cancelled_seq.is_some() {", """
        if self.refunded {return State::Refunded}
        if self.allocation.is_some() {return State::Paid}""")
    replace("checkout/mod.rs", ".filter(|e| e.cancelled_seq.is_none())",
            ".filter(|e| e.cancelled_seq.is_none() && e.allocation.is_none())")
    replace("checkout/mod.rs", "            payment_ref: None,", "            payment_ref:e.allocation.as_ref().map(|m|m.payment_ref),")
    insert("stores/mod.rs", "        if matches!(r.action, Action::Withdraw) {", """
        let held=w.checkout_reserved(&r.world_id,r.target.unwrap(),at).ok_or(Reason::Unavailable)?;
        if held>0 && (matches!(r.action,Action::Withdraw) || held>=lot.free(at.0) &&
                     matches!(r.action,Action::Buy{..}|Action::Bid{..})){return Err(Reason::Reserved)}""")
    replace("stores/view.rs","available: l.free(t),",
            "available: l.free(t).saturating_sub(w.checkout_reserved(world_id,lot_id,w.now).unwrap_or(u16::MAX)),")
    append(LAB / "tests.rs", '#[path="joint.rs"]\nmod joint;')


def test(seeds):
    archive = work / "fixture.tar"
    git("archive", "--output", str(archive), "HEAD", "core", "app/Cargo.toml", "app/src/main.rs",
        "server/Cargo.toml", "server/src/main.rs", "Cargo.lock", "Cargo.toml", str(LAB),
        "lab/world-v6/80-social", "lab/idea_diversity", "lab/initiatives/weights.json",
        "lab/fixtures.json", "lab/study-v1.json", "data/world/kyiv-2019", "data/world/cities",
        "data/world/start_cities.toml", "data/world/migration.toml", "data/initiative-needs",
        "data/initiative-needs-atlas")
    subprocess.run(["tar", "-xf", archive, "-C", work], check=True)
    wire()
    for seed in seeds:
        result = subprocess.run(
            ["cargo", "test", "--locked", "--offline", "-p", "aiworld-core", "--test", "delivery143",
             "checks::joint::", "--", "--nocapture", "--test-threads=1"], cwd=work,
            env={**os.environ, "AIWORLD_SOCIAL":"OFF", "DELIVERY_SEED":str(int(seed))}, text=True,
            stdout=subprocess.PIPE)
        if result.returncode:
            print(result.stdout, file=sys.stderr)
            result.check_returncode()
        entries = [json.loads(s.split("JOINT ",1)[1]) for s in result.stdout.splitlines() if "JOINT {" in s]
        if len(entries) != 5 or "1 passed; 0 failed" not in result.stdout:
            raise ValueError(result.stdout)
        for row in entries:
            print(json.dumps(row,sort_keys=True),flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="r6-143-") as tmp:
        work=Path(tmp)
        test(sys.argv[1:] or ["143001"])
