"""Read the frozen set without importing it into the Studio worker."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "world-v5" / "45-local"
sys.path.insert(0, str(OLD))

from dossier import plan


def samples():
    rows = (HERE / "cases.tsv").read_text(encoding="utf-8").splitlines()[1:]
    assert len(rows) == 30
    for index, row in enumerate(rows):
        prompt, cue, *swap = row.split("\t")
        seed = 62000 + index * 100
        yield f"{index+1:02d}", prompt, cue, seed
        assert bool(swap) == (index < 15)
        if swap:
            goal, alternate = swap
            other = prompt.replace(plan(prompt)["goal"], goal)
            assert plan(other) == dict(plan(prompt), goal=goal)
            yield f"{index+1:02d}b", other, alternate, seed


def reproduce():
    import json
    data = [json.loads(line) for line in (OLD / "evidence/selector.jsonl").read_text().splitlines()]
    primary, swaps = [{r["index"]: r["picks"] for r in data if r["arm"] == arm}
                      for arm in ("C", "swap")]
    assert len(primary) == len(swaps) == 20 and primary.keys() == swaps.keys()
    same = sum(p == swaps[k] for k, p in primary.items())
    assert same == 10
    print(f"Recorded #45 choices unchanged: {same}/20")


if __name__ == "__main__":
    reproduce()
    print("New prompts with swaps:", len(list(samples())))
