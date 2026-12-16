"""Check the historical observation without reading or changing a player's database."""
import argparse
import hashlib
import json
from pathlib import Path

from audit import check


def historical(directory):
    totals = json.loads((directory / "summary.json").read_text(encoding="utf8"))["totals"]
    rows = json.loads((directory / "rows.json").read_text(encoding="utf8"))
    check(len(rows) == 80 and {(r["seed"], r["arm"]) for r in rows}
          == {(s, a) for s in range(57201, 57217) for a in "ABCDX"}, "not test2")
    expected = dict(met=[48, 72, 51, 57, 36], completed=[18, 298, 479, 470, 486],
                    done=[0, 0, 181, 175, 187], accepted=[0, 0, 195, 190, 202],
                    hobby=[0, 148770, 143100, 145530, 145710],
                    rest=[81900, 165490, 166050, 163805, 166055])
    for field, reference in expected.items():
        values = [sum(r["metrics"].get(field, 0) for r in rows if r["arm"] == a) for a in "ABCDX"]
        check(reference == values == [totals[a].get(field, 0) for a in "ABCDX"], field)
        print(field, values)
    print("rows.json SHA-256", hashlib.sha256((directory / "rows.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    historical(p.parse_args().directory)
