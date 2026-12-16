"""Optional isolated test when the complete server build lacks memory.

Pass the four .rlib paths of serde, serde_json, rusqlite, tempfile from
the current Cargo target/debug, and only from the trusted local build.
Unlike the standard Cargo command this checks ONLY the events_db module.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
NAMES = ("serde", "serde_json", "rusqlite", "tempfile")


def main():
    profile = Path(sys.argv[1]).resolve()
    compiled = [Path(p).resolve() for p in sys.argv[2:]]
    if len(compiled) != len(NAMES):
        raise SystemExit("feed.py TARGET/debug SERDE_RLIB JSON_RLIB RUSQLITE_RLIB TEMPFILE_RLIB")
    # Include production code literally. Only the unrelated HTTP handlers
    # and simulation scheduler are absent.
    src = (ROOT / "server/src/adapter.rs").read_text()
    i = src.index("pub fn format_time(t: i64) -> String {")
    j = src.index("\n}", i) + 2
    time_rs = json.dumps(str(ROOT / "core/src/time.rs"), ensure_ascii=False)
    feed_rs = json.dumps(str(ROOT / "server/src/events_db.rs"), ensure_ascii=False)
    wrapper = (f"#[path={time_rs}] mod time;\n"
               "mod adapter {use crate::time::SimTime;\n" + src[i:j] +
               f"\n}}\n#[path={feed_rs}] mod events_db;\n")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        (tmp / "feed.rs").write_text(wrapper)
        cmd = ["rustc", "--edition=2024", "--test", "-A", "dead_code",
               str(tmp / "feed.rs"), "-o", str(tmp / "feed")]
        folders = {profile / "deps"} | set((profile / "build").glob("*/*/out"))
        for p in sorted(folders):
            if p.is_dir():
                cmd += ["-L", "dependency=" + str(p)]
        for name, p in zip(NAMES, compiled, strict=True):
            if not (p.is_relative_to(profile) and p.match(f"lib{name}-*.rlib") and p.is_file()):
                raise SystemExit(f"Expected a trusted local {name} rlib")
            cmd += ["--extern", f"{name}={p}"]
        subprocess.run(cmd, check=True)
        result = subprocess.check_output([tmp / "feed", "events_db", "--test-threads=1"], text=True)
        print(result)
        if "a_private_page_keeps_its_cursor_but_no_subject_or_amount ... ok" not in result:
            raise SystemExit("missing payment privacy test")


if __name__ == "__main__":
    main()
