"""Reproduce №60's double credit on an isolated copy (expected red on R6)."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "world-v5" / "60-acceptance"))
from desktop import check, launch, studio
from evidence import observe, delta

OLD = "5e4e9d5430e680b9219de376b3802d872ce014f5"
CREDIT = {"targets": [1], "ops": [{"op": "add_cash", "uah": 13.37}]}


def main(exe, root):
    with TemporaryDirectory(prefix="save79-") as tmp:
        with launch(Path(exe).resolve(), Path(root).resolve(), Path(tmp).resolve()) as app:
            st = app.call("/app/api/state")
            check(st["commit"] == OLD and st["version"] == "0.3.2", "not R6")
            key = studio(app, 7900)
            first = observe(app, key)
            copy = app.clone(key)
            app.close()
            app.open(copy)
            check(first == observe(app, copy), "copy changed before test")
            states = [first]
            for _ in range(2):
                # Pilot only: consume the reply but pretend the user didn't see it.
                app.call("/api/god", CREDIT)
                states.append(observe(app, copy))
            app.close()
            app.open(key)
            check(first == observe(app, key), "original changed")
            print("cash:", [s["cash"] for s in states], "events:", [s["events"] for s in states],
                  "retry:", sorted(delta(*states[1:])), "original: OK")
            check(states[1]["cash"] == first["cash"] + 1337, "first credit lost")
            return int(states[1] != states[2])


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
