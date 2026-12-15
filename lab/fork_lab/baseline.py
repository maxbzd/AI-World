"""Exercise the existing alternative via the original desktop + two named copies."""
import sys
from desktop import desktop

for seed in [230001, 230002]:
    with desktop(sys.argv[1]) as app:
        original = app.create(seed)
        app.call("/app/api/world/close", {})
        before = app.fingerprint(original)
        ids = []
        for op in [None, {"op": "add_cash", "uah": 5000}, {"op": "shock", "percent": 25}]:
            key = app.call(f"/app/api/worlds/{original}/duplicate", {"reseed": False})["id"]
            ids.append(key)
            app.call(f"/app/api/worlds/{key}/open", {})
            if op:
                app.call("/api/god", {"targets": [1], "ops": [op], "note": "Fork Lab"})
            app.call("/api/run", {"days": 90})
            app.call("/app/api/world/close", {})
        for key in ids[1:]:
            result = app.call(f"/app/api/compare/{ids[0]}/{key}")
            print(seed, sorted(result), result["shared"], result["split"],
                  [result["rows"][0][s]["cash"] for s in ("left", "right")])
        assert before == app.fingerprint(original)
        assert len(app.call("/app/api/worlds")["worlds"]) == 4
