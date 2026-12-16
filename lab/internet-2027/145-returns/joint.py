"""Assemble pinned, unmerged code in a new temporary directory, test and discard."""
from pathlib import Path
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile

LAB=Path("lab/internet-2027/145-returns")
DEL=Path("lab/internet-2027/143-delivery")
SHA="76a98adac3a6c7c9d20de8aca2e274a56f3745ae"
BASE="5f3e190d7498f94ad6a0635a7e2181822f46b224"
PINS=("9cf054ed6edcf5659b41ac1789a765df1530bb5f",
      "a171671863ec61ada5fd961abea7bcbdfdd4014c",
      "621075a75045b7c4e18a3e5f7737c296ef1c34c4")


def git(*args):
    return subprocess.check_output(["git",*args])


def archive(dst,sha,paths):
    file=dst/"input.tar"
    git("archive","--output",str(file),sha,*paths)
    subprocess.run(["tar","-xf",file,"-C",dst],check=True)
    file.unlink()


def prepare(dst):
    for rev in (*PINS,SHA,"HEAD"):
        if git("merge-base",BASE,rev).decode().strip()!=BASE:
            raise ValueError(rev)
    archive(dst,SHA,["core","Cargo.toml","Cargo.lock","app/Cargo.toml","app/src/main.rs",
                     "server/Cargo.toml","server/src/main.rs",str(DEL),"lab/world-v6/80-social",
                     "lab/idea_diversity","lab/initiatives/weights.json","lab/fixtures.json",
                     "lab/study-v1.json","data/world/kyiv-2019","data/world/cities",
                     "data/world/start_cities.toml","data/world/migration.toml",
                     "data/initiative-needs","data/initiative-needs-atlas"])
    archive(dst,"HEAD",["core/src/returns",str(LAB)])
    # Use the exact pinned #143 adapters for allocation and pay. Keep their
    # calendar, consent rules, event indexes, seals and single shared revision.
    kit=runpy.run_path(str(dst/DEL/"joint.py"),init_globals={"work":dst})
    if tuple(kit["PINS"].values())!=PINS:
        raise ValueError("unexpected upstream pins")
    kit["wire"]()
    insert,replace,append=(kit[k] for k in ("insert","replace","append"))
    insert("lib.rs","pub mod delivery;","pub mod returns;")
    insert("events.rs","    Delivery { record:","    Returns { record: Box<crate::returns::Record> },")
    insert("events.rs",'            Event::Delivery { .. } => "delivery",','            Event::Returns { .. } => "returns",')
    insert("events.rs","            Event::Delivery { .. } |","            Event::Returns { .. } => None,")
    insert("world.rs","    pub(crate) delivery:", "    pub(crate) returns: crate::returns::Book,")
    insert("world.rs","        let original = if self.delivery.is_empty()",
           "        let original=if self.returns.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.returns).unwrap()))};")
    insert("world.rs","            Event::Delivery { record } => {","""            Event::Returns { record } => {
                if record.check(self,self.journal_revision+1,t).is_err(){return}
                if let Some(lot)=record.replacement_lot(){ self.stores.quarantine_exchange(lot); }
                record.apply(self);
            }""")
    insert("store.rs","    pub(crate) fn delivery_db",
           "    pub(crate) fn returns_db(&self)->Result<&Connection>{self.delivery_db()}")
    insert("store.rs","            visit(row.get(2)?, t, ev)?;", """
            let private=matches!(ev,Event::Returns{..});
            if private!=(row.get_ref(3)?.as_str()?=="returns") || private && row.get::<_,Option<i64>>(4)?.is_some(){
                bail!("bad support index");
            }""")
    insert("sim.rs","            if let Event::Delivery { record }",
           "            if let Event::Returns{record}=&ev{record.check(&sim.world,seq,t)?;}")
    insert("replay.rs","            Event::Delivery { record } =>",
           "            Event::Returns{record}=>record.check(world,seq,at)?,")
    insert("sim.rs","        sim.world.delivery.verify","        sim.world.returns.verify(&sim.store)?;")
    # A partial refund must not allocate stock again or mark goods returned.
    replace("checkout/mod.rs","total_minor == q.total_minor\n                && e.state(t.0) == State::Paid",
            """w.returns_permit(&key.world_id,key.id,transaction_id,total_minor)
                && e.state(t.0) == State::Paid""")
    replace("checkout/mod.rs","&& w.delivery.cancelled(key.id)",
            "&& (w.delivery.cancelled(key.id) == (total_minor == q.total_minor))")
    insert("checkout/mod.rs","    let refund = r.status == p::Status::Refunded;",
           "    if r.status==p::Status::PartiallyRefunded {return}")
    for module in ("payments","stores","checkout","delivery"):
        append("core/src/"+module+"/mod.rs",(dst/LAB/(module+".rs")).read_text())
    # During joint replay verify every stored snapshot against its originating
    # order/payment/parcel and stock at that step, not today's inventory.
    insert("returns/mod.rs","        let o = &f.order;", "        if crate::delivery::support_facts(w,&c.world_id,c.order_id,at).as_ref()!=Some(f){return Err(Reason::Conflict)}")
    append(DEL/"joint.rs",(dst/LAB/"joint.rs").read_text())
    # One appointed case per process, with a different key for every world.
    for name in ("tests.rs","joint.rs"):
        p=dst/DEL/name
        body=p.read_text().replace('const ID: &str = "sim.143";','''fn world145()->&'static str {
            static K:std::sync::OnceLock<String>=std::sync::OnceLock::new();
            K.get_or_init(||format!("sim145.{}.{}",seed(),std::env::var("CASE145").unwrap()))
        }''')
        p.write_text(re.sub(r"\bID\b","world145()",body))


MODES=("cancel","partial","exchange","reserved","denial","timeout","appeal","withdraw")


def run(dst,seeds):
    prepare(dst)
    base=["cargo","test","--locked","--offline","-p","aiworld-core","--test","delivery143"]
    subprocess.run([*base,"--no-run"],cwd=dst,check=True)
    for seed in seeds:
        for mode in MODES:
            proc=subprocess.run([*base,"checks::joint::support145","--","--exact","--nocapture","--test-threads=1"],
                                text=True,cwd=dst,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                env={**os.environ,"DELIVERY_SEED":str(seed),"CASE145":mode,"AIWORLD_SOCIAL":"OFF"})
            entries=[json.loads(s.split("CASE145 ",1)[1]) for s in proc.stdout.splitlines() if "CASE145 {" in s]
            if proc.returncode or len(entries)!=1 or "1 passed; 0 failed" not in proc.stdout:
                raise RuntimeError((seed,mode,proc.stdout,proc.stderr[-1600:]))
            print(json.dumps(entries[0],sort_keys=True),flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="support145-") as work:
        run(Path(work),list(map(int,sys.argv[1:])) or [145001])
