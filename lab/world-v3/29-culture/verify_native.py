"""Compile a probe of unchanged aiworld-core and read only a fresh synthetic fixture."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from contextlib import closing
from tempfile import TemporaryDirectory

from journal import project


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CARGO = os.environ.get("CARGO", "cargo")
RUSTC = os.environ.get("RUSTC", "rustc")
ROWS = "SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"
EVIDENCE = "SELECT seq,t,kind,subject,payload FROM events WHERE kind IN " \
           "('action_resolved','effects','group_monthly') ORDER BY seq"


def build(path):
    # Cargo may store dependency artifacts in deps/ or in a new intermediate layout.
    # Consume its reported artifact and linking paths rather than guessing.
    out = subprocess.run([CARGO, "build", "--locked", "--offline", "-p", "aiworld-core",
                          "--lib", "--message-format=json"], cwd=ROOT, check=True,
                         stdout=subprocess.PIPE, text=True, encoding="utf-8").stdout
    libs, native, main = set(), set(), None
    for line in out.splitlines():
        row = json.loads(line)
        if row["reason"] == "build-script-executed":
            native.update(row["linked_paths"])
        elif row["reason"] == "compiler-artifact":
            for name in map(Path, row["filenames"]):
                if name.suffix in {".rlib", ".rmeta", ".so", ".dll", ".dylib"}:
                    libs.add(str(name.parent))
                if row["target"]["name"] == "aiworld_core" and name.suffix == ".rlib":
                    main = name
        elif row["reason"] == "compiler-message":
            # Preserve relevant build diagnostics even though Cargo's stdout is consumed.
            message = row["message"].get("rendered")
            if message:
                print(message, end="", file=sys.stderr)
    if main is None:
        raise ValueError("no core library artifact")
    options = [f"-Ldependency={p}" for p in sorted(libs)]
    options.extend(f"-L{p}" for p in sorted(native))
    subprocess.run([RUSTC, "--edition=2024", "--extern", f"aiworld_core={main}",
                    *options, str(HERE / "engine_probe.rs"), "-o", str(path)], check=True)


def fixture_read(path, query):
    # This helper is fed only paths from TemporaryDirectory below.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only = ON")
        return db.execute(query).fetchall()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def inspect(a, made):
    events = fixture_read(a, EVIDENCE)
    full = fixture_read(a, ROWS)
    view = project(events, made["course_t"])
    by_seq = {seq: (t, json.loads(p)) for seq, t, _, _, p in events}
    matches = [e for e in view["public_posts"] if e[:3] == (made["post_seq"], 1, made["post_id"])]
    check(len(matches) == 1, "public post differs from Rust engine")
    seq, _, _, likes = matches[0]
    delta = next(d for action in by_seq[seq][1]["actions"] for _, d in action["effects"]
                 if d["type"] == "post")
    check(set(delta) == {"type", "id", "text", "topic", "likes", "comments", "new_followers"},
          "post record changed; review the visibility contract")
    meets = [key for key, host, guest in view["attended"]
             if (host, guest) == (1, 2) and by_seq[key][0] == made["meeting_t"]]
    check(len(meets) == 1, "the actual mutual meeting did not project")
    details = {}
    for form in ("practice", "course"):
        matches = [e for e in view["sessions"]
                   if e[2:6] == (2, "drawing", form, 90)
                   and by_seq[e[0]][0] == made[f"{form}_t"]]
        check(len(matches) == 1, "the actual performed lesson did not project")
        key, index, *_ = matches[0]
        action = by_seq[key][1]["actions"][index]
        check(action["primitive"]["kind"] == "leisure", "unexpected lesson API")
        details[form] = {"seq": key, "minutes": action["minutes"]}
    check(fixture_read(a, ROWS) == full, "observation wrote events")
    return {**details, "post": {"seq": seq, "likes": likes, "viewer_evidence": None},
            "meeting": {"seq": meets[0], "participants": [1, 2], "practice_evidence": None},
            "course_minor": made["course_minor"], "rows_before": len(full)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="compare the fixture with native-proof.json")
    options = parser.parse_args()
    with TemporaryDirectory(prefix="ai-world29-") as tmp:
        directory = Path(tmp).resolve()
        exe = directory / ("probe.exe" if os.name == "nt" else "probe")
        build(exe)
        args = [str(exe), str(ROOT / "data" / "world" / "kyiv-2019"), str(directory)]
        a, b = (directory / k for k in ("observed.db", "silent.db"))
        # Rust refolds both copies only after the observation of A.
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              encoding="utf-8") as probe:
            made = json.loads(probe.stdout.readline())
            out = inspect(a, made)
            try:
                report, _ = probe.communicate("continue\n", timeout=30)
            except subprocess.TimeoutExpired:
                probe.kill()
                probe.wait()
                raise
            check(probe.returncode == 0, "engine probe failed")
        digests = report.splitlines()
        aa, bb = fixture_read(a, ROWS), fixture_read(b, ROWS)
        check(len(digests) == 2 and digests[0] == digests[1] and aa == bb
              and len(aa) > out["rows_before"], "observation changed the fold or continuation")
        out.update(rows_after=len(aa), world_digest=digests[0],
                   event_sha256=hashlib.sha256(json.dumps(aa).encode()).hexdigest())
        if options.verify:
            expected = json.loads((HERE / "native-proof.json").read_text(encoding="utf-8"))
            check(out == expected, "engine stage or observable events differ from the reference")
        print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
