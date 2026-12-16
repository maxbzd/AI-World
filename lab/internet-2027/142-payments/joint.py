"""Build a disposable checkout of #93 plus #142. No merge, push, copied PR or shell interpolation."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
DEST = Path(sys.argv[1]).resolve()
HISTORY = "bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0"
if DEST.exists():
    raise SystemExit("Pass a new, unused path")
subprocess.run(["git", "clone", "--shared", "--no-checkout", str(ROOT), str(DEST)], check=True)
for args in (["sparse-checkout", "init", "--cone"],
             ["sparse-checkout", "set", "core", "app/src", "server/src", "data/initiative-needs",
              "data/world/kyiv-2019", "data/initiative-needs-atlas", "lab/idea_diversity",
              "lab/initiatives", "lab/world-v6/80-social", "lab/internet-2027/93-history"],
             ["checkout", "--detach", HISTORY]):
    subprocess.run(["git", "-C", str(DEST), *args], check=True)


def replace(file, old, new):
    p = DEST / file
    src = p.read_text()
    if src.count(old) != 1:
        raise RuntimeError(f"Recheck {file}, anchor {old!r}")
    p.write_text(src.replace(old, new))


def section(file, anchor, end=""):
    s = (ROOT / file).read_text()
    pos = s.index(anchor)
    return s[pos:s.index(end, pos)] if end else s[pos:]


for file in ["core/src/lib.rs", "core/src/events.rs", "core/examples/payment142.rs"]:
    shutil.copyfile(ROOT / file, DEST / file)
shutil.copytree(ROOT / "core/src/payments", DEST / "core/src/payments")

# One revision, studio replacement and SQL connection, owned by #93.
w = "core/src/world.rs"
replace(w, "pub journal_revision: i64,", "pub journal_revision: i64,\n    pub payments: crate::payments::Index,")
anchor = "            Event::WorldCreated { seed, start, home_city, .. } => {"
replace(w, anchor, section(w, "            Event::Payment { record } => {", anchor) + anchor)
anchor = "        if self.pilots.is_empty()"
replace(w, anchor, section(w, "        let original = if self.payments.is_empty()", anchor) + anchor)
s = "core/src/store.rs"
anchor = "            if crate::history::digital::record(&event).is_some()"
replace(s, anchor, section(s, "            if matches!(event, Event::Payment", "            visit(row.get(2)?") + anchor)
for f in ["core/src/payments/tests.rs", "core/src/payments/commit.rs"]:
    p = DEST / f
    p.write_text(p.read_text().replace("payment_db()", "history_connection()"))
anchor = "            sim.world.apply(t, &ev);"
replace("core/src/sim.rs", anchor, "            crate::payments::check(&sim.world, seq, t, &ev)?;\n" + anchor)
anchor = "        if let Some(check) = check {"
replace("core/src/sim.rs", anchor, "        crate::payments::verify(sim.store.history_connection(), &sim.world)?;\n" + anchor)
anchor = "        world.apply(at, ev);"
replace("core/src/replay.rs", anchor, "        crate::payments::check(world, seq, at, ev)?;\n" + anchor)
server = "server/src/events_db.rs"
replace(server, "if digital::concealed(&payload) {",
        'if digital::concealed(&payload) || kind=="payment" || payload.get("type").and_then(Value::as_str)==Some("payment") {')
with (DEST / server).open("a") as out:
    out.write(section(server, "#[cfg(test)]\nmod payment_privacy"))

# Cross-module idempotency, both at admission and replay. These temporary
# adapters are needed only with #93. Do not put its implementation into #142.
history = "core/src/history/digital/mod.rs"
payments = "core/src/payments/mod.rs"
replace(history, "impl State {", """impl State {
    pub(crate) fn seen_key(&self, world:&str, key:&str)->bool {
        self.0.get(world).is_some_and(|scope|scope.requests.contains_key(key))
    }""")
replace(payments, "impl Index {", """impl Index {
    pub(crate) fn seen_key(&self, world:&str, key:&str)->bool {
        self.scopes.get(world).is_some_and(|scope|scope.requests.contains_key(key))
    }""")
anchor = "        let scope = w.payments.scopes.get(&self.world_id);"
replace(payments, anchor, "        if w.digital.seen_key(&self.world_id,&self.request_id) {return Err(Reason::Conflict)}\n" + anchor)
anchor = "        let t = &self.target;"
replace(history, anchor, "        if w.payments.seen_key(&self.world_id,&self.request_id) {return Err(Conflict)}\n" + anchor)
with (DEST / "core/src/payments/tests.rs").open("a") as out:
    out.write(Path(__file__).with_name("joint.rs").read_text())
print("Disposable checkout ready:", DEST)
