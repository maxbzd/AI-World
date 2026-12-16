"""Combine the actual pinned Rust sources in a temporary directory only."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory

UPSTREAM = "3ef9412f35e70d722efdad417cc19dc30e5d7b9d"
BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
INPUTS = (
    "9cf054ed6edcf5659b41ac1789a765df1530bb5f",
    "a171671863ec61ada5fd961abea7bcbdfdd4014c",
    "621075a75045b7c4e18a3e5f7737c296ef1c34c4",
    "76a98adac3a6c7c9d20de8aca2e274a56f3745ae",
)
LAB = Path("lab/internet-2027/144-reputation")
SUPPORT = Path("lab/internet-2027/145-returns")
DELIVERY = Path("lab/internet-2027/143-delivery")


def git(*args):
    return subprocess.check_output(["git", *args])


def prepare(dst):
    # Reuse #145's real admission, refund and handover harness. Its "HEAD"
    # refers to #145, never the current branch or a moving PR head.
    for sha in (*INPUTS, UPSTREAM, "HEAD"):
        if git("merge-base", BASE, sha).decode().strip() != BASE:
            raise ValueError(sha)
    builder = dst / "upstream.py"
    builder.write_bytes(git("show", f"{UPSTREAM}:{SUPPORT}/joint.py"))
    kit = runpy.run_path(str(builder))
    if (*kit["PINS"], kit["SHA"]) != INPUTS:
        raise ValueError("unexpected pins")
    archive = kit["archive"]

    def pinned(folder, rev, paths):
        archive(folder, UPSTREAM if rev == "HEAD" else rev, paths)

    kit["prepare"].__globals__["archive"] = pinned
    kit["prepare"](dst)
    archive(dst, "HEAD", ["core/src/reputation", str(LAB)])
    helpers = runpy.run_path(str(dst / DELIVERY / "joint.py"), init_globals={"work": dst})
    insert, append = helpers["insert"], helpers["append"]
    insert("lib.rs", "pub mod delivery;", "pub mod reputation;")
    insert("events.rs", "    Delivery { record:", "    Reputation { record: Box<crate::reputation::Record> },")
    insert("events.rs", '            Event::Delivery { .. } => "delivery",',
           '            Event::Reputation { .. } => "reputation",')
    insert("events.rs", "            Event::Delivery { .. } |", "            Event::Reputation { .. } => None,")
    insert("world.rs", "    pub(crate) delivery:", "    pub(crate) reputation: crate::reputation::Book,")
    insert("world.rs", "        let original = if self.delivery.is_empty()",
           "        let original=if self.reputation.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.reputation).unwrap()))};")
    insert("world.rs", "            Event::Delivery { record } => {", """
            Event::Reputation { record } => {
                let seq=self.journal_revision+1;
                if record.check(self,seq,t).is_err(){return}
                record.apply(self,seq);
            }""")
    insert("store.rs", "    pub(crate) fn delivery_db",
           "    pub(crate) fn reputation_db(&self)->&Connection{&self.conn}")
    insert("store.rs", "            visit(row.get(2)?, t, ev)?;", """
            let review=matches!(ev,Event::Reputation{..});
            if review!=(row.get_ref(3)?.as_str()?=="reputation") || review && row.get::<_,Option<i64>>(4)?.is_some(){
                bail!("bad review index");
            }""")
    insert("sim.rs", "            if let Some(check) = &mut check {", """
            if let Event::Reputation { record } = &ev {
                record.check_sources(&sim.store)?;
                if check.is_none() { record.check(&sim.world,seq,t)?; }
            }""")
    insert("replay.rs", "            Event::Delivery { record } =>",
           "            Event::Reputation{record}=>record.check(world,seq,at)?,")
    insert("sim.rs", "        sim.world.delivery.verify", "        sim.world.reputation.verify(&sim.store)?;")
    joint = dst / DELIVERY / "joint.rs"
    body = joint.read_text()
    for mark, call in [
        ("    let tx = pay(&mut s, &terms, p::Operation::Pay)?",
         "    post144(&mut s, order, 2, rep::Reason::Unavailable)?; // only a reservation"),
        ("    let paid = balances(&s);",
         "    post144(&mut s, order, 2, rep::Reason::Unavailable)?; // paid, not received"),
        ("    let mut wait = 0;", """
    post144(&mut s, order, 3, rep::Reason::Unavailable)?;
    if !cancelled { misbound(&mut s,order)?; }
    let review144=post144(&mut s, order, 2, if cancelled {rep::Reason::Unavailable} else {rep::Reason::Applied})?;
    s=open(&dir.db())?;"""),
        ("    let workflow_us = begin.elapsed().as_micros();",
         "    conclude144(&mut s,&dir.db(),order,review144,cancelled,target,&mode)?;"),
    ]:
        if body.count(mark) != 1:
            raise ValueError(mark)
        body = body.replace(mark, call + "\n" + mark)
    joint.write_text(body)
    append(DELIVERY / "joint.rs", (dst / LAB / "joint.rs").read_text())


def run(dst, seeds):
    prepare(dst)
    base = ["cargo", "test", "--locked", "--offline", "-p", "aiworld-core", "--test", "delivery143"]
    subprocess.run([*base, "--no-run"], cwd=dst, check=True)
    for seed in seeds:
        for mode in ("cancel", "partial", "exchange", "appeal"):
            p = subprocess.run([*base, "checks::joint::support145", "--", "--exact", "--nocapture",
                                "--test-threads=1"], cwd=dst, capture_output=True, text=True,
                               env={**os.environ, "DELIVERY_SEED": str(seed), "CASE145": mode,
                                    "AIWORLD_SOCIAL": "OFF"})
            if p.returncode or "1 passed; 0 failed" not in p.stdout:
                raise ValueError((seed, mode, p.stdout, p.stderr[-1800:]))
            out = {}
            for tag in ("REVIEW144", "CASE145"):
                hits = [json.loads(x.split(tag+" ",1)[1]) for x in p.stdout.splitlines() if tag+" {" in x]
                if len(hits) != 1:
                    raise ValueError(p.stdout)
                out[tag] = hits[0]
            print(json.dumps(out,sort_keys=True), flush=True)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="r6-review-") as tmp:
        run(Path(tmp), [int(n) for n in sys.argv[1:]] or [144001])
