"""№69. Pair seven alternatives on fresh, fictional R6 histories; no external provider."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from control import old, control
from audit import inspect_world, check
from report import write

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TOPICS = ["ремонт", "акустика", "транспорт", "музыка", "доступная среда"]
SERIES = {
    "dev": [(69001 + i, i % 3) for i in range(4)],
    "main": [(69101 + i, i % 3) for i in range(24)],
    "unseen": [(69201 + i, 3 + i % 2) for i in range(8)],
    "owner": [(69301 + i, i + 1) for i in range(4)],
}
DIGEST = "e82c8f0ff2d1786284b25c213dd29b0749ac262d"
BLOBS = {"adapter": "9e3c791412731800d2d7d7a95145198e822fa3e7",
         "digest": "14fb81193978559d73969e5a8fd8cba0f675aa2b",
         "events_db": "f86300fd4a6e4a3bc47538ba2503ba380b17d6ad"}


def reader(folder):
    """Use exact #46 modules and only the time formatter from its adapter."""
    for name, sha in BLOBS.items():
        src = subprocess.check_output(["git", "--no-lazy-fetch", "show",
                                       f"{DIGEST}:server/src/{name}.rs"], cwd=ROOT)
        actual = hashlib.sha1(f"blob {len(src)}\0".encode() + src).hexdigest()
        check(actual == sha, f"wrong #46 source: {name}")
        if name == "adapter":
            fmt = re.search(rb"pub fn format_time\(.*?\n}", src, re.S).group()
            src = b"use aiworld_core::time::SimTime;\n" + fmt
        (folder / f"{name}.rs").write_bytes(src)
    path = folder / "modules.rs"
    path.write_text('mod adapter;\n#[allow(dead_code)] mod events_db;\n'
                    '#[path="digest.rs"] mod digest46;\n', encoding="utf-8")
    return str(path)


def build(folder, digest):
    """Resolve exact dependencies from Cargo, not whichever hashed .rlib sorts first."""
    cmd = ["cargo", "build", "--release", "--locked", "--message-format=json-render-diagnostics",
           "-p", "aiworld-core", "--lib"]
    libs = {}
    for line in subprocess.check_output(cmd, cwd=ROOT).splitlines():
        item = json.loads(line)
        if item.get("reason") != "compiler-artifact":
            continue
        for filename in item["filenames"]:
            if filename.endswith(".rlib"):
                libs[item["target"]["name"]] = Path(filename)
    binary = folder / ("probe.exe" if os.name == "nt" else "probe")
    target = libs["aiworld_core"].parent
    if target.name == "deps":
        target = target.parent
    args = ["rustc", "--edition=2024", str(HERE / "probe.rs"), "-o", str(binary)]
    for path in (target / "deps", *sorted((target / "build").glob("*/*/out"))):
        if path.is_dir():
            args.extend(["-L", f"dependency={path}"])
    env = os.environ.copy()
    names = ["aiworld_core", "serde_json"]
    if digest:
        env["MODULES46"] = reader(folder)
        args += ["--cfg", "digest46"]
        names.extend(["anyhow", "serde", "rusqlite"])
    for name in names:
        args.extend(["--extern", f"{name}={libs[name]}"])
    subprocess.run(args, check=True, cwd=ROOT, env=env)
    return binary


def board(menu, cautious=False):
    """Six slots, exactly as #58. Ineligible or missing workshops have no edges."""
    slots = []
    for person in menu["people"]:
        row = []
        for firm in person["eligible"]:
            offer = menu["offers"][firm-1]
            if cautious and offer["status"] in {"disputed", "refuted"}:
                continue
            check(offer["terms"]["seats"] == 3, "unexpected capacity")
            row.extend(range(3*(firm-1), 3*firm))
        slots.append(tuple(row))
    return tuple(slots)


def swap(plan, available, goals):
    """Fixed buyers and ticket multiset. Only trade if at least one more goal fits."""
    out = list(plan)
    for i in range(6):
        for j in range(i+1, 6):
            a, b = out[i], out[j]
            if b in available[i] and a in available[j] and a//3 != b//3:
                if goals[i] == b//3 and goals[j] == a//3:
                    out[i], out[j] = b, a
    return tuple(out)


def choose(menu):
    goals = [menu["skills"].index(p["goal"]) for p in menu["people"]]
    raw, safe = board(menu), board(menu, True)
    d = old.ideas.apply(old.ideas.SIMPLE, raw)
    m = swap(d, raw, goals)
    return dict(D=d, A=old.ideas.apply(old.ideas.BASELINE, raw), M=m, P=m, U=(-1,) * 6,
                R=swap(old.ideas.apply(old.ideas.SIMPLE, safe), safe, goals),
                F=d, T=d, N=(-1,) * 6)


def trial(binary, seed, theme, digest):
    with tempfile.TemporaryDirectory(prefix="discovery69-") as temp:
        cmd = [str(binary), temp, str(seed), str(theme)]
        with subprocess.Popen(cmd, cwd=ROOT, text=True, encoding="utf-8", env=old.environment(),
                              stdout=subprocess.PIPE, stdin=subprocess.PIPE) as proc:
            try:
                menu = json.loads(proc.stdout.readline())
                plans = choose(menu)
                complete, _ = proc.communicate(json.dumps(plans) + "\n")
            except Exception:
                proc.kill()
                raise
            check(proc.returncode == 0, f"native trial failed {seed}")
        results = [json.loads(x) for x in complete.splitlines()]
        check(seed == menu["seed"], "wrong seed")
        return inspect_world(Path(temp), TOPICS[theme], menu, plans, results, digest)


def run():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--series", choices=[*SERIES, "test"], required=True)
    ap.add_argument("--out", type=Path, required=True, help="a new directory")
    ap.add_argument("--digest46", action="store_true",
                    help="compile and run original #46 reader from local Git objects")
    args = ap.parse_args()
    check(not args.out.exists(), "choose a NEW output folder")
    control()
    groups = ["main", "unseen"] if args.series == "test" else [args.series]
    results = []
    with tempfile.TemporaryDirectory(prefix="probe69-") as td:
        binary = build(Path(td), args.digest46)
        for group in groups:
            for seed, theme in SERIES[group]:
                row = trial(binary, seed, theme, args.digest46)
                row["group"] = group
                results.append(row)
                print(seed, TOPICS[theme], "verified", flush=True)
    write(args.out, results)


if __name__ == "__main__":
    run()
