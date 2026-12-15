"""Review committed observations without compiling Rust or starting a world."""
import json
from pathlib import Path

from desktop import check
from measure import compatible
from report import read, report, percentiles

DATA = Path(__file__).resolve().parent / "results"


def milliseconds(samples):
    check(samples and min(samples) > 0, "missing time")
    if len(samples) == 1:
        return f"{samples[0] / 1000:.1f}"
    return " / ".join(f"{x / 1000:.1f}" for x in percentiles(samples))


def stream_pair(a, b, n, days, repeat, candidate):
    check(a["exe"] == "stock" and b["exe"] == candidate, "wrong comparison")
    check(a["n"] == n and a["steps"] == [days] * repeat and a["events"] > 0, "unexpected stream")
    for field in ("n", "seed", "steps", "event_sha256", "events", "digest"):
        check(a[field] == b[field], f"different {field}")
    for row in a, b:
        check(len(row["http_us"]) == len(row["pages"]) == repeat, "incomplete timing")
        check(min(row["pages"]) > 0 and sum(row["pages"]) * 500 >= row["events"], "missing pages")
    return f'{n} {candidate}: {milliseconds(a["http_us"])} -> {milliseconds(b["http_us"])} ms, {a["events"]} events'


def envelope(row):
    check(row["desktop"] == "stock" and row["starter_limit"] == 1000
          and row["n"] == 3000 and row["seed"] == 53153, "wrong loader experiment")
    check([s["day"] for s in row["checks"]] == [1, 2], "missing restart")
    check(all(s["open_snapshot_us"] > 0 and s["peak_kib"] > 0 for s in row["checks"])
          and row["step_us"] > 0 and row["pilot_peak_kib"] > 0 and row["pilot_bytes"] > 0
          and row["ram_mib"] >= 1024 and row["disk_mib"] >= 640, "invalid loader sample")
    check(row["events"] > 0 and len(bytes.fromhex(row["journal"])) == 32
          and len(bytes.fromhex(row["step_digest"])) == 8, "missing loader digest")
    return f'Stock Desktop, 3,000: {row["events"]} events, restart {row["checks"][1]["open_snapshot_us"]/1000:.1f} ms'


def main():
    pilot = read([DATA / "pilot.jsonl"])
    selection = read([DATA / "selection.jsonl"])
    for groups, sizes, labels in [(pilot, [150, 500, 1000, 3000], ["a", "a", "profile"]),
                                  (selection, [1000, 3000], ["a", "b", "c"])]:
        check(set(groups) == {(n, 53001) for n in sizes}, "missing pilot sizes")
        for group in groups.values():
            check([r["variant"] for r in group] == labels, "unexpected pilot order")
    for key in selection:
        compatible(pilot[key][0], selection[key][0])
    print("Pilot and selection: identical proofs")
    holdout = read([DATA / f"{s}.jsonl" for s in [53011, 53012, 53013]])
    report(holdout, "b", holdout=True)
    fresh = read([DATA / "53101.jsonl"])
    check(set(fresh) == {(n, 53101) for n in [150, 500, 1000, 3000]}, "missing clean sizes")
    report(fresh, "b")

    def loads(file):
        return [json.loads(line) for line in (DATA / file).read_text().splitlines()]

    check(loads("threshold.json") == [dict(intercepted_not_sent=[151, 150],
          cancelled_dialogs=[151, 1000], created_worlds=0)], "unexpected dialog threshold")
    fixture, = loads("envelope.json")
    print(envelope(fixture))
    print("Desktop (ms): dossier, name, name + ID; rendered by name")
    ui = loads("desktop.jsonl")
    check([(r["people"], r["days"]) for r in ui] == [(150, 7), (151, 1), (500, 7), (1000, 7)],
          "incomplete UI series")
    for r in ui:
        values = [r[k] for k in ("dossier_us", "plain_us", "search_us")]
        check(all(len(samples) == 20 for samples in values), "incomplete searches")
        print(r["people"], *map(milliseconds, values), 20 - len(r["missing_plain"]), "/ 20")
    expected = [(150, 1, 20, "wake"), (500, 7, 1, "wake"), (1000, 31, 1, "wake"),
                (500, 7, 1, "combined")]
    stream = loads("stream.jsonl")
    check(len(stream) == 2 * len(expected), "incomplete stream comparisons")
    for i, config in enumerate(expected):
        print(stream_pair(stream[2 * i], stream[2 * i + 1], *config))
    early, stopped = loads("limited.jsonl")
    check(early["status"] and early["checkpoint"] is None and stopped["status"]
          and 0 < stopped["checkpoint"] == stopped["last_complete"]["day"] < 31,
          "invalid disk failure checkpoints")
    print("Evidence consistent. This checks the records, not a fresh execution.")


if __name__ == "__main__":
    main()
