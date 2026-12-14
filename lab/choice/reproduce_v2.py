"""Из корня: python3 lab/choice/reproduce_v2.py [--out <новый каталог>]."""
import argparse
import hashlib
import subprocess
import tempfile
from pathlib import Path

from reproduce import ROOT, executable  # устанавливает один поток до импорта NumPy
from experiment import dump, independent, splits
from experiment_v2 import ContextDataset, compare, fit_v2, reference
from model import HERE, PLAN
from model_v2 import V2, V2_PATH, load_v2


def run(out):
    protocol = V2["worlds_inclusive"]
    ranges = splits(protocol)
    stress_config = V2["stress"]
    stress = range(stress_config["seeds"][0], stress_config["seeds"][1] + 1)
    # Прошлый test никогда не используется ни для подбора, ни для отчёта v2.
    old = splits(PLAN["worlds_inclusive"])
    used = set().union(*ranges.values())
    if not stress or used.intersection(stress) or set(old["test"]) & (used | set(stress)):
        raise ValueError("Пересечение миров новой и архивной проверки")
    benchmark = reference()
    binary = executable()
    with tempfile.TemporaryDirectory(prefix="choice-v2-data-") as tmp:
        def sample(name, seeds, cfg=V2):
            print(f"{name}: {seeds.start}..{seeds.stop - 1}", flush=True)
            path = Path(tmp) / f"{name}.jsonl"
            with path.open("wb") as f:
                subprocess.run(
                    [binary, "--context", "--seed", str(seeds.start), "--worlds", str(len(seeds)),
                     "--people", str(cfg["people"]), "--weeks", str(cfg["weeks"])],
                    cwd=ROOT, check=True, stdout=f)
            return ContextDataset(path, seeds, parameters=cfg)

        train = sample("train", ranges["train"])
        val = sample("validation", ranges["validation"])
        selection = fit_v2(train, val, out)
        print("SHA-256 v2:", selection["weights_sha256"], flush=True)
        weights = load_v2(out / "weights_v2.json")
        test = sample("test", ranges["test"])
        shifted = sample("stress", stress, stress_config)
        independent(train, val, test, shifted)
        result = {
            "protocol_sha256": hashlib.sha256(V2_PATH.read_bytes()).hexdigest(),
            "reference_sha256": V2["reference_weights_sha256"],
            "selection": selection,
            "samples": {k: s.summary for k, s in zip(
                ("train", "validation", "test", "stress"), (train, val, test, shifted), strict=True)},
            "test": compare(test, weights, benchmark),
            "stress": compare(shifted, weights, benchmark),
        }
        dump(out / "evaluation_v2.json", result)
        for name in ("test", "stress"):
            print(name, result[name]["contrasts"])
        for file in ("weights_v2.json", "fixtures_v2.json", "evaluation_v2.json"):
            committed = HERE / file
            if committed.exists():
                print(file, "совпадает" if committed.read_bytes() == (out / file).read_bytes()
                      else "отличается от сохранённого (проверьте версии и BLAS)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="новый каталог для результатов v2")
    out = parser.parse_args().out
    if out is None:
        out = Path(tempfile.mkdtemp(prefix="choice-v2-results-"))
    else:
        out.mkdir(parents=True, exist_ok=False)
    print("Результаты:", out.resolve(), flush=True)
    run(out)
