"""Negative controls for a fixed fictional game fixture; not an identity resolver."""
from itertools import combinations
import json

# Four distinct visible game roles, deliberately identical handles. Each private
# resident is an integer fixture label. No consent has been given in this phase.
roles = [("A", 1), ("A", 2), ("A", 3), ("B", 1)]
pairs = list(combinations(roles, 2))
same_name = pairs  # All four display strings in the fixture are the same.
same_actor = [(a, b) for a, b in pairs if a[0] == b[0]]
scope_only = []  # There are no explicitly disclosed role pairs.

def measure(pairs):
    return {"unconsented_pairs_displayed": len(pairs),
            "pairs_spanning_different_residents": sum(a[0] != b[0] for a, b in pairs)}

results = {name: measure(p) for name, p in
           [("nickname_merge", same_name), ("publish_actor_key", same_actor),
            ("explicit_direct_pairs", scope_only)]}
assert list(results.values()) == [
    {"unconsented_pairs_displayed": 6, "pairs_spanning_different_residents": 3},
    {"unconsented_pairs_displayed": 3, "pairs_spanning_different_residents": 0},
    {"unconsented_pairs_displayed": 0, "pairs_spanning_different_residents": 0},
]
print(json.dumps(results, sort_keys=True))
