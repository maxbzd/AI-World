"""Descriptive check, not a causal estimate. Restrict to post-operation weeks."""
import json
import sys
from collections import Counter
from pathlib import Path

from verify import read


def impact(rows):
    out = Counter()
    for (payload,) in rows:
        for action in json.loads(payload)["actions"]:
            if action["ok"]:
                out["ok_actions"] += 1
                out["minutes_of_ok_actions"] += action["minutes"]
                kind = action["primitive"]["kind"]
                if kind == "leisure":
                    out["leisure_minutes"] += action["minutes"]
                if kind == "meet":
                    out["ok_meet_primitives"] += 1
            for _, delta in action["effects"]:
                if delta["type"] == "message":
                    out["message_effects"] += 1
                if delta["type"] == "relation":
                    out["relation_deltas"] += 1
    return out


if __name__ == "__main__":
    query = ("SELECT payload FROM events WHERE t>288000 AND t<=298080 "
             "AND kind='action_resolved' ORDER BY seq")
    for label in ("a", "b"):
        groups = [read(Path(sys.argv[1]) / f"held-{i}" / f"{label}.db", query)
                  for i in range(92101, 92107)]
        if not all(groups):
            raise ValueError("missing follow-up actions")
        totals = sum(map(impact, groups), Counter())
        print(label, dict(sorted(totals.items())))
