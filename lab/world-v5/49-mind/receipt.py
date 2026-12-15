"""Shrink a synthetic live run. No worlds, names, databases or prompts in the tape."""

import argparse
import hashlib
import json
from pathlib import Path


def comparable(rows):
    for row in rows:
        yield {k: v for k, v in row.items() if k not in ("elapsed", "seconds", "choices")} | {
            "choices": [{k: v for k, v in c.items() if k != "seconds"} for c in row["choices"]]
        }


def outcome(rows):
    raw = json.dumps(
        list(comparable(rows)),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf8")).hexdigest()


def compact(data):
    if data["meta"]["source"] != "live":
        raise ValueError("only a live run may be archived")
    rows = data["rows"]
    return dict(
        meta=data["meta"],
        summary=data["summary"],
        outcome=outcome(rows),
        calls=[
            {k: c[k] for k in ("request", "text", "input", "output", "complete", "seconds")}
            for row in rows
            for c in row["choices"]
            if "request" in c
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("tape", type=Path)
    a = parser.parse_args()
    archived = compact(json.loads(a.source.read_text(encoding="utf8")))
    with a.tape.open("x", encoding="utf8") as dest:
        # One object per line after the header for review in a diff.
        for item in [{k: v for k, v in archived.items() if k != "calls"}, *archived["calls"]]:
            print(
                json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                file=dest,
            )
    print(archived["outcome"], len(archived["calls"]))
