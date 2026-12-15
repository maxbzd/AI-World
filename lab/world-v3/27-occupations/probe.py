"""Run a tiny client of the unmodified core, without registering a Cargo example."""
import json
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def capture():
    output = subprocess.check_output(
        ["cargo", "build", "--locked", "-p", "aiworld-core", "--lib",
         "--message-format=json-render-diagnostics"], cwd=ROOT,
    )
    paths = set()
    externs = {}
    for line in output.splitlines():
        item = json.loads(line)
        if item["reason"] == "compiler-artifact":
            for file in map(Path, item["filenames"]):
                paths.add(file.parent)
                name = item["target"]["name"]
                if name in {"aiworld_core", "serde_json"} and file.suffix == ".rlib":
                    externs[name] = file
    with tempfile.TemporaryDirectory() as folder:
        binary = Path(folder, "probe.exe")
        cmd = ["rustc", "--edition=2024", str(HERE / "probe.rs"), "-o", str(binary)]
        for path in sorted(paths):
            cmd.extend(["-L", f"dependency={path}"])
        for name, path in externs.items():
            cmd.extend(["--extern", f"{name}={path}"])
        subprocess.run(cmd, cwd=ROOT, check=True)
        return json.loads(subprocess.check_output([binary], cwd=ROOT))


if __name__ == "__main__":
    from ledger import replay, require

    saved = [json.loads(line) for line in (HERE / "core.jsonl").read_bytes().splitlines()]
    actual = capture()
    require(actual["journal"] == saved, "fixed in-memory transcript changed")
    require(actual["occupation"] == {"field": "music", "schedule": "freelance"}
            and actual["wage_minor"] == 0, "unexpected profile or wage")
    book = replay(saved, dict.fromkeys([1, 2, 3, 4, 6], 100000))
    require(list(book.cash.values()) == actual["ending"], "cash != in-memory core")
    print("core ↔ replay OK:", len(saved), "events;", len(book.paid), "payments;", book.cash)
