"""Compile an out-of-tree Rust probe against the unmodified locked core."""
import atexit
import json
import os
import subprocess
import tempfile
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = HERE / "target"


@cache
def build():
    env = dict(os.environ, CARGO_INCREMENTAL="0", CARGO_PROFILE_DEV_DEBUG="0")
    result = subprocess.run(
        ["cargo", "build", "-p", "aiworld-core", "--locked", "--lib",
         "--target-dir", str(TARGET), "--message-format=json-render-diagnostics"],
        check=True, stdout=subprocess.PIPE, cwd=ROOT, env=env,
    )
    # Cargo emits actual paths, including for split build directories.
    libs = {}
    paths = set()
    for line in result.stdout.splitlines():
        item = json.loads(line)
        if item["reason"] == "compiler-artifact":
            for path in map(Path, item["filenames"]):
                paths.add(path.parent)
                if path.suffix == ".rlib":
                    libs[item["target"]["name"]] = path
    # Each process owns its executable. Concurrent runs cannot overwrite a
    # running probe or leave a build racing with another process's cleanup.
    workspace = tempfile.TemporaryDirectory(dir=TARGET, prefix="probe-")
    probe = Path(workspace.name) / ("probe.exe" if os.name == "nt" else "probe")
    cmd = ["rustc", "--edition=2024", str(HERE / "engine.rs"), "-o", str(probe)]
    for path in sorted(paths):
        cmd.extend(["-L", f"dependency={path}"])
    for name in ("aiworld_core", "serde_json"):
        cmd.extend(["--extern", f"{name}={libs[name]}"])
    try:
        subprocess.run(cmd, cwd=ROOT, check=True)
    except BaseException:
        workspace.cleanup()
        raise
    atexit.register(workspace.cleanup)
    return probe, workspace


def worlds(requests, *, replay=False):
    """Each (index, case) creates a fresh private Store, even on A/A repeats."""
    probe, _workspace = build()
    args = [f"{i}:{case}" for i, case in requests]
    with tempfile.TemporaryDirectory(dir=TARGET) as path:
        result = subprocess.run([str(probe), path, "replay" if replay else "normal", *args],
                                check=True, cwd=ROOT,
                                stdout=subprocess.PIPE)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    if [f"{r['index']}:{r['case']}" for r in rows] != args:
        raise ValueError("Incomplete engine export")
    return rows
