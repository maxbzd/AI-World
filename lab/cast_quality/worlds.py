"""Необязательная сверка с текущим движком. Только искусственные карточки и SQLite :memory:."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .cards import HERE, ROOT, materialize
from .corpus import cases
from .fixtures import example


def artifacts():
    # Спрашиваем у Cargo фактические пути, не гадаем о раскладке target и хешах.
    build = subprocess.run(
        ["cargo", "test", "--release", "--locked", "--workspace", "--offline",
         "--no-run", "--message-format=json"],
        cwd=ROOT, stdout=subprocess.PIPE, check=True,
    )
    dirs, libs = set(), {}
    for raw in build.stdout.splitlines():
        msg = json.loads(raw)
        if msg["reason"] != "compiler-artifact":
            continue
        name = msg["target"]["name"]
        for path in msg["filenames"]:
            dirs.add(Path(path).parent)
            if name in {"aiworld_core", "serde_json"} and path.endswith(".rlib"):
                libs[name] = path
    return ([f"-Ldependency={folder}" for folder in sorted(dirs)]
            + [f"--extern={key}={libs[key]}" for key in ("aiworld_core", "serde_json")])


def main():
    data = [
        (f"{c.id}/{shape}", materialize(c.before, example(c, shape=shape), c.locked))
        for c in cases().values()
        for shape in ("card", "changes")
    ]
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder) / ("worlds.exe" if sys.platform == "win32" else "worlds")
        subprocess.run(
            ["rustc", "--edition=2024", HERE / "worlds.rs", "-o", binary, *artifacts()],
            cwd=ROOT, check=True,
        )
        subprocess.run([binary], input=json.dumps(data).encode(), cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
