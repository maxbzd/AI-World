"""Predeclared independent worlds; no selection by outcome, no paid models."""
import argparse
import json
import random
import statistics as stats
from collections import defaultdict
from desktop import desktop


def score(view):
    """Information visible in one of the candidate views. Not a user study."""
    log = view.get("recipe", {}).get("verify", {})
    s = view.get("summary", {})
    return sum((
        all(key in log for key in ("seq", "at", "event")),
        bool(view.get("timeline")),
        all(key in s for key in ("hero", "contacts", "district", "world")),
        "gains" in s,
    ))


def metrics(summary):
    a, b = summary["world"]
    up, down, same, died = summary["gains"]
    n = a["n"]
    assert n == b["n"] == 20 and up + down + same + died == n
    assert 0 <= died < n, "no common survivors; rates undefined"
    pa, pb = summary["projects"]
    return {
        "earnings_per_initial_UAH": (b["income"] - a["income"]) / (100 * n),
        "stable_delta_pp": 100 * (b["stable"] - a["stable"]) / n,
        "completed_delta": pb - pa,
        "gained_pct": 100 * up / (n - died),
        "lost_pct": 100 * down / (n - died),
        "unchanged_pct": 100 * same / (n - died),
        "excluded_pct": 100 * died / n,
    }


def interval(values):
    rng = random.Random(23)
    n = len(values)
    means = sorted(stats.fmean(rng.choices(values, k=n)) for _ in range(10_000))
    return [round(value, 4) for value in (stats.fmean(values), means[249], means[9749])]


def pair(app, key, action, selected):
    src = selected["source"]
    before = app.fingerprint(key)
    body = dict(source=src, hero=1, days=90, action=action)
    result = app.lab(key, body)
    s, data = result["summary"], result["recipe"]
    expected = data["verify"]
    assert data["source"] == src and expected["a"] == expected["aa"]
    assert expected["seq"] == src["last"] + 1 and expected["at"] == src["start"]
    assert expected["end"] - expected["at"] == 90 * 1440
    event = expected["event"]
    assert event["targets"] == [1] and event["type"] == "god"
    op = {"op": "add_cash", "uah": 5000} if action == "grant" else {"op": "shock", "percent": 25}
    assert event["ops"] == [op]
    l, r = result["timeline"][0]
    assert l["hero"] == selected["heroes"][0]["cash"]
    change = 500_000 if action == "grant" else -(max(0, l["hero"]) // 4)
    assert r["hero"] - l["hero"] == change
    assert result["timeline"][-1][0]["day"] == 90
    for i in (0, 1):
        assert result["timeline"][-1][i]["hero"] == s["hero"][i]["cash"]
        for scope in ("contacts", "district", "world"):
            assert result["timeline"][-1][i][scope] == s[scope][i]["cash"]
    assert len(json.dumps(data).encode()) <= 8192
    assert score(result) == 4
    assert app.lab(key, data) == result
    assert before == app.fingerprint(key)
    assert len(app.call("/app/api/worlds")["worlds"]) == 1
    assert not list(app.data.glob("aiworld-fork-*"))
    return result


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("exe")
    cli.add_argument("--series", type=int, default=0, help="0 = pilot, 1 = first holdout")
    args = cli.parse_args()
    start = 230001 + 100 * args.series
    worlds = 12 if args.series else 2
    samples = {"grant": defaultdict(list), "shock": defaultdict(list)}
    for seed in range(start, start + worlds):
        with desktop(args.exe) as app:
            key = app.create(seed)
            preview = app.lab(key)
            assert preview["source"]["seed"] == str(seed)
            for action, dataset in samples.items():
                result = pair(app, key, action, preview)
                summary = result["summary"]
                for name, value in metrics(summary).items():
                    dataset[name].append(value)
                print(json.dumps({"seed": seed, "action": action, "scores": [
                    score({"summary": summary}),
                    score({k: result[k] for k in ("recipe", "timeline")}), score(result)],
                    "hero_cash": [r["cash"] for r in summary["hero"]],
                    "earnings": [r["income"] for r in summary["world"]],
                    "stable": [r["stable"] for r in summary["world"]],
                    "projects": summary["projects"], "gains": summary["gains"],
                    "log": result["recipe"]["verify"]["b"]["log"]}), flush=True)
    for action, dataset in samples.items():
        for name, values in dataset.items():
            print(json.dumps({"action": action, "metric": name, "values": values,
                              "mean_low_high": interval(values)}))
    print(f"PASS: {worlds} worlds, {worlds * 2} pairs + {worlds * 2} exact repeats")


if __name__ == "__main__":
    main()
