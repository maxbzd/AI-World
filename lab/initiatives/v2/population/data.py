"""Produce byte-repeated, disjoint, offline cohorts; no outcomes are read here."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import platform
import subprocess

from ..generate import SPLITS as OLD_SPLITS, now, save, sha

HERE = Path(__file__).resolve().parent
PROTOCOL_PATH = HERE / "protocol.json"
PROTOCOL = json.loads(PROTOCOL_PATH.read_text())
COHORTS = PROTOCOL["cohorts"]
TRAIN = ("train16", "train20")
VALIDATE = ("validate16", "validate20")
HOLDOUT = ("test16", "test20", "transfer12", "transfer18")
SHARD = PROTOCOL["shard_worlds"]
BASE_MANIFEST_PATH = HERE.parent / "manifest.json"
BASE_MANIFEST = json.loads(BASE_MANIFEST_PATH.read_text())


def validate_cohorts(cohorts):
    if set(cohorts) != set(TRAIN + VALIDATE + HOLDOUT):
        raise ValueError("missing or unexpected population cohort")
    used = {s for c in OLD_SPLITS.values() for s in range(c["seed"], c["seed"] + c["worlds"])}
    for key, c in cohorts.items():
        people, seed, worlds = (c[k] for k in ("people", "seed", "worlds"))
        if (not all(type(v) is int for v in (people, seed, worlds))
                or people != int(key[-2:]) or not 12 <= people <= 20
                or not 0 < worlds <= 200 or worlds % SHARD or seed < 9020001):
            raise ValueError(f"invalid population cohort: {key}")
        seeds = range(seed, seed + worlds)
        if not used.isdisjoint(seeds):
            raise ValueError(f"overlapping population cohort: {key}")
        used.update(seeds)


def shards(directory, cohort):
    c = COHORTS[cohort]
    return [(seed, directory / f"{cohort}-{seed}.jsonl")
            for seed in range(c["seed"], c["seed"] + c["worlds"], SHARD)]


def version(name):
    return subprocess.check_output([name, "--version"], text=True).strip()


def verify_hashes(root, expected):
    if not expected:
        raise ValueError("empty checksum index")
    root = root.resolve()
    for path, digest in expected.items():
        file = (root / path).resolve()
        if not file.is_relative_to(root) or not file.is_file() or sha(file) != digest:
            raise ValueError(f"wrong or missing pinned file: {path}")


def check_sources():
    """Fail before expensive simulation if the registered inputs do not match."""
    validate_cohorts(COHORTS)
    if (BASE_MANIFEST["protocol"]["base"] != PROTOCOL["simulator_base"]
            or any(PROTOCOL[k] != BASE_MANIFEST["protocol"][k]
                   for k in ("weeks", "horizon_weeks"))):
        raise ValueError("wrong simulator base or horizon")
    verify_hashes(Path.cwd(), BASE_MANIFEST["source_sha256"])
    # Also pin numerical training inputs that are compared, not trained again.
    verify_hashes(HERE.parent, BASE_MANIFEST["result_sha256"])
    versions = {k: version(k) for k in ("rustc", "cargo")}
    versions["python"] = platform.python_version()
    for k, value in versions.items():
        # A distribution may append build metadata to the same toolchain version.
        if value.split()[:2] != BASE_MANIFEST[k].split()[:2]:
            raise ValueError(f"wrong {k}: expected {BASE_MANIFEST[k]}, got {value}")
    return versions


def generate(directory, executable, jobs):
    versions = check_sources()
    executable = executable.resolve(strict=True)
    if jobs < 1:
        raise ValueError("jobs must be positive")
    directory.mkdir()
    start = now()
    tasks = [(cohort, seed, path) for cohort in COHORTS for seed, path in shards(directory, cohort)]

    def one(task):
        cohort, seed, path = task
        argv = [str(executable), "--seed", str(seed), "--worlds", str(SHARD),
                "--people", str(COHORTS[cohort]["people"]), "--weeks", str(PROTOCOL["weeks"])]
        with path.open("xb") as out:
            subprocess.run(argv, stdout=out, check=True)
        expected = sha(path)
        if hashlib.sha256(subprocess.check_output(argv)).hexdigest() != expected:
            raise ValueError(f"shard did not reproduce: {path.name}")
        print(f"{path.name}: SHA-256 {expected}", flush=True)
        return path.name, expected

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        hashes = dict(pool.map(one, tasks))
    save(directory / "generation.json",
         dict(repeated=2, start_utc=start, end_utc=now(), protocol_sha256=sha(PROTOCOL_PATH),
              binary_sha256=sha(executable), shards_sha256=hashes, **versions))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--exe", type=Path, default=Path("target/debug/examples/initiative_dataset"))
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    generate(a.directory, a.exe, a.jobs)
