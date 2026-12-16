"""Recompute the paired comparisons in RESULTS.md from the small published summaries.

This is a consistency check, not a replacement for the SQLite audit and paired
reruns in campaign.py. Usage: python3 -B analysis.py [path/to/results]
"""
import json
import sys
from pathlib import Path
from statistics import median

BATCHES = {"pilot": (152001, 4), "holdout": (152101, 8), "clean": (152201, 8)}
POLICIES = {"control": "Контроль", "cheap": "A", "likes": "B"}


def verified(path, name):
    sample = json.loads((path / f"{name}.json").read_text(encoding="utf8"))
    assert sample["mutations_rejected"] == ["source", "index", "label", "seal"]
    data = sample["worlds"]
    start, size = BATCHES[name]
    assert [w["base_off"]["seed"] for w in data] == list(range(start, start + size))
    for w in data:
        base = w["base_off"]
        for mode in POLICIES:
            a = w[mode]
            assert a["mode"] == mode
            assert a["seed"] == base["seed"] and a["digest7"] == base["digest7"]
            assert a["likes"] == w["control"]["likes"] and a["rates"] == [100, 200]
            app = 2 if mode == "likes" and a["likes"][1] > a["likes"][0] else 1
            assert a["app"] == app
            assert 0 <= a["purchases"] <= a["applications"] <= a["impressions"] <= a["reads"][app-1]
            assert a["gross"] == 12345 * a["purchases"]
            assert a["spent"] == a["impressions"] * a["rates"][app-1]
            assert a["held"] == a["spent"] + a["returned"] == (0 if mode == "control" else 600)
            assert a["returned"] >= 0
            assert a["legacy"] + a["spent"] == max(a["estimate"], a["spent"])
            assert a["read_minutes"] == a["reads"][0] * 2 + a["reads"][1] * 3
            assert a["sponsored_minutes"] == a["impressions"] * (app + 1)
            if a["impressions"]:
                assert a["first_card"]["label"] == "Реклама · вымышленный мир AI World"
                assert a["first_card"]["post_id"] == a["post"]
                assert a["first_card"]["app_id"] == app
                assert a["first_card"]["author"] == a["author"]
            assert len(bytes.fromhex(a["log_sha256"])) == 32
    return data


def score(x):
    return x["purchases"], -x["spent"]


def compare(name, sample):
    pairs = [(w["cheap"], w["likes"]) for w in sample]
    a, b = (sum(score(x) > score(y) for x, y in pairs),
            sum(score(x) < score(y) for x, y in pairs))
    print(name, "n:", len(sample), "same app:", sum(x["app"] == y["app"] for x, y in pairs),
          "A / B / tie:", a, b, len(sample) - a - b)


def main(path):
    groups = {g: verified(path, g) for g in BATCHES}
    withheld = groups["holdout"] + groups["clean"]
    print("| Группа | Вариант | Чтений | Минут всех / с меткой | Показы | Заявки | Оплаты | Расход | Возврат |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, worlds in groups.items():
        for mode, title in POLICIES.items():
            rows = [w[mode] for w in worlds]
            reads = sum(sum(r["reads"]) for r in rows)
            mins = sum(r["read_minutes"] for r in rows)
            marked = sum(r["sponsored_minutes"] for r in rows)
            rest = " | ".join(str(sum(r[k] for r in rows)) for k in
                              ("impressions", "applications", "purchases", "spent", "returned"))
            print(f"| {name} | {title} | {reads} | {mins} / {marked} | {rest} |")
    print()
    print("| Вариант | Медиана процесса, мс | Максимум RSS, КиБ | Медиана интервала, мс |")
    print("|---|---:|---:|---:|")
    for mode, title in {"old": "R6", "off": "OFF", **POLICIES}.items():
        p = [w["perf"][mode] for w in withheld]
        elapsed = median(r["wall_ms"] for r in p)
        peak = max(r["rss_kib"] for r in p)
        interval = median(r["us30" if mode in ("old", "off") else "run_us"] for r in p)
        print(f"| {title} | {elapsed:.1f} | {peak} | {interval/1000:.1f} |")
    print()
    for name, worlds in groups.items():
        compare(name, worlds)
    compare("holdout+clean", withheld)
    for mode in POLICIES:
        rows = [w[mode] for w in withheld]
        print(mode, {k: sum(r[k] for r in rows) for k in (
            "read_minutes", "sponsored_minutes", "impressions", "applications", "purchases",
            "gross", "held", "spent", "returned", "estimate", "legacy")})
        print("no sale after spend:", [r["seed"] for r in rows if r["spent"] and not r["purchases"]])
        print("nonzero overlap:", sum(r["estimate"] >= r["spent"] > 0 for r in rows),
              "changed reads:", sum(w["control"]["reads"] != w[mode]["reads"] for w in withheld),
              "median ad_us:", median(w["perf"][mode]["ad_us"] for w in withheld))
    original = [w["base_off"] for worlds in groups.values() for w in worlds]
    print("R6 events:", sum(r["events"] for r in original),
          "creator payments:", sum(len(r["legacy"]) for r in original))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main(Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).resolve().parent / "measured")
