"""Optional artificial contract smoke test. Build the unchanged core library."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from artificial import demonstration
from trace56 import ROOT, closing_db, require
from workshop import acceptable


def verify_receipts(path, approved):
    """Independently read every charge after three opens of the native DB."""
    expected = [(2, 2, [(1, 12000), (2, -12000)])]
    if approved:
        expected.append((1, 3, [(2, 20000), (3, -20000)]))
    paid, refused = [], []
    with closing_db(path) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite")
        require(db.execute("select count(*) from llm_calls").fetchone() == (0,), "model calls")
        for payload, in db.execute(
                "select payload from events where kind='action_resolved' order by seq"):
            event = json.loads(payload)
            for step in event["actions"]:
                p = step["primitive"]
                cash = sorted((i, e["amount"]) for i, e in step["effects"] if e["type"] == "cash")
                if p.get("op") != "pay":
                    require(not cash, "cash outside payment")
                elif step["ok"]:
                    paid.append((p["deal"], event["id"], cash))
                else:
                    require(not cash, "rejected payment changed wallet")
                    refused.append((p["deal"], event["id"]))
    require(paid == expected and refused == [(1, 3), (2, 2), (1, 1), (1, 3)],
            f"unexpected receipts: {paid}, {refused}")


def main():
    build = subprocess.run(["cargo", "build", "--release", "--locked", "--message-format=json",
                            "-p", "aiworld-core", "--lib"],
                           cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True)
    records = [json.loads(line) for line in build.stdout.splitlines()]
    library, = [Path(p) for record in records if record.get("reason") == "compiler-artifact"
                and record["target"]["name"] == "aiworld_core"
                for p in record["filenames"] if p.endswith(".rlib")]
    check(library)


def check(library):
    src, runs = demonstration()
    plans = []
    for run, valid in ((src, True), (runs["self"], False), (runs["shown"], True)):
        require(acceptable(run.signed.need.task, run.delivery) == valid
                and (run.status == "paid") == valid, "plan/receipt mismatch")
        plans.append(",".join(map(str, run.delivery)))
    # Support both Cargo layouts (flat deps and per-crate build outputs).
    profile = next(folder for folder in library.parents if folder.name == "release")
    flags = []
    for directory in (profile / "deps", *sorted((profile / "build").glob("*/*/out"))):
        if directory.is_dir():
            flags.extend(["-L", f"dependency={directory}"])
    with tempfile.TemporaryDirectory(prefix="demand56-bridge-") as folder:
        exe = Path(folder) / ("check.exe" if os.name == "nt" else "check")
        subprocess.run(["rustc", "--edition=2024", str(Path(__file__).with_suffix(".rs").resolve()),
                        "--extern", f"aiworld_core={library}", *flags,
                        "-o", str(exe)], cwd=ROOT, check=True)
        safe = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH") if k in os.environ}
        subprocess.run([str(exe), folder, *plans], env=safe, cwd=ROOT, check=True)
        verify_receipts(Path(folder) / "right.db", True)
        verify_receipts(Path(folder) / "wrong.db", False)
        print("SQLite: 3 verified payments; 8 rejected attempts without charges")


if __name__ == "__main__":
    main()
