"""Only open the sealed worlds once the published train-only model is present."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
PLAN = json.loads((HERE / "protocol.json").read_text(encoding="utf8"))


def checksum(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def splits(spec):
    if set(spec) != {"train", "validation", "test", "transfer"}:
        raise ValueError("Wrong splits")
    used = set()
    result = {}
    for name, parts in spec.items():
        worlds = result[name] = []
        for people, first, count in parts:
            if not 5 <= people <= 1000 or count <= 0:
                raise ValueError("Invalid group")
            for seed in range(first, first+count):
                if seed in used:
                    raise ValueError("Related worlds cannot cross splits")
                used.add(seed)
                worlds.append((people, seed))
        if not worlds:
            raise ValueError("Empty split")
    return result


def generate(directory, exe, closed, jobs):
    if closed:
        from adviser import load, read
        load()
        seal = read(HERE / "seal.json")
        for split in ("train", "validation"):
            if checksum(directory / (split + ".jsonl")) != seal["data"][split]:
                raise ValueError("Run and verify the training cohorts first")
    if jobs < 1:
        raise ValueError("Use positive jobs")
    directory.mkdir(parents=True, exist_ok=True)
    parts = splits(PLAN["seeds"])
    for name in (("test", "transfer") if closed else ("train", "validation")):
        path = directory / (name + ".jsonl")
        if path.exists():
            raise FileExistsError(path)

        def one(pair):
            people, seed = pair
            try:
                return subprocess.check_output(
                    [exe, "--seed", str(seed), "--people", str(people)])
            except subprocess.CalledProcessError as exc:
                raise ValueError(f"Stopped on seed {seed}, no substitution") from exc

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            rows = list(pool.map(one, parts[name]))
        with path.open("xb") as out:
            out.writelines(rows)
        print(name, len(rows), checksum(path), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("exe", type=Path)
    p.add_argument("--closed", action="store_true")
    p.add_argument("--jobs", type=int, default=2)
    args = p.parse_args()
    generate(args.directory, args.exe.resolve(strict=True), args.closed, args.jobs)
