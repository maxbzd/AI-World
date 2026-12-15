"""Build only the existing locked core; keep worlds and observer binary temporary."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}


def build(directory):
    proc = subprocess.run(
        ["cargo", "build", "--locked", "--release", "-p", "aiworld-core", "--lib",
         "--message-format=json-render-diagnostics"],
        cwd=ROOT, env=ENV, text=True, stdout=subprocess.PIPE, check=True,
    )
    # Use the actual paths reported by Cargo, not a stale glob in target.
    libs = {}
    paths = set()
    for row in proc.stdout.splitlines():
        data = json.loads(row)
        for f in data.get("filenames", []):
            if f.endswith((".so", ".dylib", ".dll", ".rlib")):
                paths.add("dependency=" + str(Path(f).parent))
                if f.endswith(".rlib"):
                    libs[data["target"]["name"]] = f
        paths.update(data.get("linked_paths", []))
    exe = directory / ("probe.exe" if os.name == "nt" else "probe")
    cmd = ["rustc", "--edition=2024", "-O", str(HERE / "probe.rs"), "-o", str(exe)]
    for path in sorted(paths):
        cmd.extend(["-L", path])
    for name in ("aiworld_core", "serde_json", "anyhow"):
        cmd.extend(["--extern", name + "=" + libs[name]])
    subprocess.run(cmd, cwd=ROOT, env=ENV, check=True)
    return exe


def observe(exe, seed, n):
    with tempfile.TemporaryDirectory(prefix="labor42-") as tmp:
        output = subprocess.check_output(
            [str(exe), str(seed), str(n), str(Path(tmp) / "studio.sqlite")], cwd=ROOT, env=ENV,
        )
        return json.loads(output)


def starts(series):
    for n, offset in [(24, 0), (120, 100)]:
        for i in range(1, (3 if series == "dev" else 12) + 1):
            yield {"dev": 42000, "eval": 43000, "confirm": 44000}[series] + offset + i, n

