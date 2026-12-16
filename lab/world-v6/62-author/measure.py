"""Paired replay + deterministic ablation. Nothing here is used by the author."""
import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path
import re
import tempfile
import time

from sample import HERE, samples
from author62 import build, compose, prepare, scene_ids
from dossier import assemble, leaves
from facts import outline
from selector import select
from runtime import peak
from smoke import desktop
from studio import post
from transfer import bind, url


def stats(nums):
    values = sorted(nums)
    return {f"p{p}": values[math.ceil(p * len(values) / 100) - 1] for p in (50, 95)}


def replay(facts, seed, row):
    calls = iter(row["calls"])

    def ask(prompt, _):
        call = next(calls)
        assert hashlib.sha256(prompt.encode()).hexdigest() == call["sha"]
        assert not call["problem"]
        return call

    picks, _ = select(ask, outline(facts), seed)
    assert next(calls, None) is None and row["picks"] == picks
    return picks


def cards(log):
    rows = [json.loads(s) for s in log.read_text(encoding="utf-8").splitlines()]
    for (key, text, cue, seed), row in zip(samples(), rows, strict=True):
        assert key == row["key"] and seed == row["seed"]
        facts, _ = prepare(text, "2019-02-01")
        choices = replay(facts, seed, row)
        for arm in ("A", "B", "R"):
            t = time.perf_counter_ns()
            picks = scene_ids("rules", facts, seed) if arm == "R" else choices
            if arm == "A":
                card = assemble(facts, picks, seed)
                warning = False
            else:
                result = compose(facts, seed, "rules" if arm == "R" else "model", picks)
                card = result["card"]
                warning = any(x.startswith("Цель") for x in result["warnings"])
            elapsed = round((time.perf_counter_ns() - t) / 1000)
            action = card["portrait"]["goals"]["short_term"][0]
            valid = re.search(cue, action.casefold().replace(facts["goal"].casefold(), "")) is not None
            yield arm, key, card, dict(action=action, hit=valid, warn=warning, picks=picks,
                                       voice=card["portrait"]["essence"], us=elapsed)


def score(data):
    first = [v for k, v in data.items() if not k.endswith("b")]
    pairs = [(data[k[:2]], v) for k, v in data.items() if k.endswith("b")]
    assert len(first) == 30 and len(pairs) == 15
    return dict(
        hits30=sum(row["hit"] for row in first),
        hits45=sum(row["hit"] for row in data.values()),
        warnings45=sum(row["warn"] for row in data.values()),
        same_scenes15=sum(a["picks"] == b["picks"] for a, b in pairs),
        same_actions15=sum(a["action"] == b["action"] for a, b in pairs),
        both_hit_changed15=sum(a["hit"] and b["hit"] and a["action"] != b["action"] for a, b in pairs),
        repeated_actions30=30 - len({v["action"] for v in first}),
        repeated_voices30=30 - len({v["voice"] for v in first}),
        repeated_first_sentences30=30 - len({v["voice"].split(".")[0] for v in first}),
    )


def verify_studio(exe, items):
    """Real validation in a disposable active draft; no world start needed."""
    os.environ["AIWORLD_LOCAL_AUTHOR"] = sys.executable
    with tempfile.TemporaryDirectory() as tmp, desktop(exe, Path(tmp)) as port:
        base = url(port)
        wid = post(base, "/app/api/worlds", dict(name="Контроль", seed=62620, studio=True, residents=5))["id"]
        prefix = f"/app/api/studio/{wid}/"
        data = post(base, prefix + "prepare", dict(offline=True))
        count = {key: 0 for key in "ABR"}
        for arm, key, card, _ in items:
            person = bind(card, data)
            body = dict(people=data["people"] + [person], scenario={}, revision=data["revision"],
                        generated=[person["id"]])
            assert post(base, prefix + "preview", body)["ok"], (arm, key)
            count[arm] += 1
        # Independently verify the shipping seed policy, not the paired lab seeds.
        copied = post(base, f"/app/api/worlds/{wid}/duplicate", dict(reseed=False))["id"]
        post(base, f"/app/api/worlds/{copied}/open", {})
        prefix = f"/app/api/studio/{copied}/"
        meta = post(base, prefix + "prepare", dict(offline=True))
        assert meta["local_author"] == {"copy": True}
        times = []
        for key, text, _, _ in samples():
            start = time.monotonic_ns()
            req = dict(description=text, mode="rules")
            actual = post(base, prefix + "local-author", dict(req, revision=meta["revision"]))
            times.append(round((time.monotonic_ns() - start) / 1e6, 1))
            expected = build(dict(req, date=meta["date"]))
            assert actual == expected, key
            person = bind(actual["card"], meta)
            body = dict(people=meta["people"] + [person], scenario={}, revision=meta["revision"],
                        generated=[person["id"]])
            assert post(base, prefix + "preview", body)["ok"], key
        return dict(replay=count, live_rules=len(times), rules_api_ms=stats(times),
                    app_peak_mib=peak(post(base, "/app/api/ping", None)["pid"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", type=Path, default=HERE / "evidence/choices.jsonl")
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    raw = [json.loads(s) for s in args.log.read_text(encoding="utf-8").splitlines()]
    items = list(cards(args.log))
    groups = {arm: {key: row for a, key, _, row in items if a == arm} for arm in "ABR"}
    result = {arm: score(data) for arm, data in groups.items()}
    result["live"] = dict(calls=sum(len(r["calls"]) for r in raw),
                          latency_ms=stats([r["ms"] for r in raw]),
                          child_peak_mib=max((c.get("children_peak_mib", 0) for r in raw for c in r["calls"]),
                                             default=None) or None)
    if args.exe:
        result["studio"] = verify_studio(args.exe, items)
    print(json.dumps(result, indent=2))
    print("Replay assembly, µs:", {k: stats([r["us"] for r in rows.values()]) for k, rows in groups.items()})
    if args.export:
        with args.export.open("w", encoding="utf-8") as f:
            print("case\tarm\tmatch\twarning\tstep", file=f)
            for arm, key, _, row in items:
                print(key, arm, int(row["hit"]), int(row["warn"]), row["action"], sep="\t", file=f)


if __name__ == "__main__":
    main()
