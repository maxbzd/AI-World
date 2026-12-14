"""Из корня: python3 lab/choice/reproduce.py [--out <новый каталог>]."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[var] = "1"

from experiment import Dataset, dump, evaluate, fit, independent, splits
from model import HERE, PLAN, load_weights

ROOT = HERE.parents[1]


def executable():
    build = subprocess.run(
        ["cargo", "build", "--locked", "-p", "aiworld-core", "--example", "choice_lab",
         "--message-format=json-render-diagnostics"],
        cwd=ROOT, check=True, stdout=subprocess.PIPE)
    for line in build.stdout.splitlines():
        item = json.loads(line)
        if item.get("executable") and item["target"]["name"] == "choice_lab":
            return item["executable"]
    raise RuntimeError("Cargo не вернул путь к генератору")


def run(out):
    ranges = splits(PLAN["worlds_inclusive"])
    binary = executable()
    with tempfile.TemporaryDirectory(prefix="choice-data-") as tmp:
        def sample(name):
            seeds = ranges[name]
            print(f"{name}: {seeds.start}..{seeds.stop - 1}", flush=True)
            path = Path(tmp) / f"{name}.jsonl"
            with path.open("wb") as f:
                subprocess.run(
                    [binary, "--seed", str(seeds.start), "--worlds", str(len(seeds)),
                     "--weeks", str(PLAN["weeks"]), "--people", str(PLAN["people"])],
                    cwd=ROOT, check=True, stdout=f)
            return Dataset(path, seeds)

        train = sample("train")
        validation = sample("validation")
        selection = fit(train, validation, out)
        frozen = load_weights(out / "weights.json")
        print("SHA-256 весов:", selection["weights_sha256"], flush=True)
        test = sample("test")
        independent(train, validation, test)
        result = {
            "protocol_sha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
            "selection": selection,
            "samples": {"train": train.summary, "validation": validation.summary, "test": test.summary},
            "test": evaluate(test, frozen),
        }
        dump(out / "evaluation.json", result)
        print("Среднее и 95%-й интервал по мирам:")
        for name, scores in result["test"]["policies"].items():
            print(name, *scores["regret"])
        for name in ("weights.json", "fixtures.json", "evaluation.json"):
            ref = HERE / name
            if ref.exists() and ref.read_bytes() != (out / name).read_bytes():
                print(f"{name} отличается от эталона (проверьте версии и BLAS)", file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="новый каталог для весов и отчёта")
    out = parser.parse_args().out
    if out is None:
        out = Path(tempfile.mkdtemp(prefix="choice-results-"))
    else:
        out.mkdir(parents=True, exist_ok=False)
    print("Результаты:", out.resolve(), flush=True)
    run(out)
