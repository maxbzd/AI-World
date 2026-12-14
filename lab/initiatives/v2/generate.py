"""Fixed, offline shards. Run as python3 -m lab.initiatives.v2.generate DIR."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text())
SPLITS = PROTOCOL["splits"]
SHARD = 8


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, allow_nan=False, ensure_ascii=False)
        f.write("\n")


def seeds(spec):
    return range(spec["seed"], spec["seed"] + spec["worlds"])


def check_splits(splits):
    used = set()
    for part, spec in splits.items():
        ids = seeds(spec)
        if (not ids or len(ids) % SHARD or len(ids) > 200 or ids.start <= 12016
                or not used.isdisjoint(ids) or spec["people"] != (20 if part == "transfer" else 16)):
            raise ValueError(f"invalid or overlapping world split: {part}")
        used.update(ids)


def paths(directory, part):
    return [directory / f"{part}-{s}.jsonl" for s in seeds(SPLITS[part])[::SHARD]]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(directory, exe, jobs):
    check_splits(SPLITS)
    directory.mkdir()
    started = now()
    tasks = [(part, seed, path) for part, spec in SPLITS.items()
             for seed, path in zip(seeds(spec)[::SHARD], paths(directory, part), strict=True)]

    def generate(task):
        part, seed, path = task
        cmd = [str(exe.resolve()), "--seed", str(seed), "--worlds", str(SHARD),
               "--people", str(SPLITS[part]["people"]), "--weeks", str(PROTOCOL["weeks"])]
        with path.open("xb") as out:
            subprocess.run(cmd, stdout=out, check=True)
        digest = sha(path)
        # Generate twice, but never combine the replicas or pass them to fitting.
        repeat = hashlib.sha256(subprocess.check_output(cmd)).hexdigest()
        if digest != repeat:
            raise ValueError(f"non-reproducible shard: {path.name}")
        print(f"{path.name}: SHA-256 verified", flush=True)
        return path.name, digest

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        hashes = dict(pool.map(generate, tasks))
    save(directory / "generation.json", {
        "start_utc": started, "end_utc": now(), "protocol_sha256": sha(HERE / "protocol.json"),
        "shard_worlds": SHARD, "repetitions": 2, "shards_sha256": hashes,
        "rustc": subprocess.check_output(["rustc", "--version"], text=True).strip(),
        "cargo": subprocess.check_output(["cargo", "--version"], text=True).strip(),
        "binary_sha256": sha(exe)
    })


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--exe", type=Path, default=Path("target/debug/examples/initiative_dataset"))
    cli.add_argument("--jobs", type=int, default=2)
    args = cli.parse_args()
    run(args.directory, args.exe, args.jobs)
