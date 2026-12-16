"""Preliminary index-cost experiment, not a runtime/memory estimate of Rust or SQLite."""
import json
from statistics import median
from time import perf_counter_ns


def compare(n):
    # Four fixed outgoing choices per account. Both implementations deduplicate by ID.
    links = [(i, (i + k) % n) for i in range(n) for k in (1, 7, 13, 17)]
    queries = [(37*i) % n for i in range(n)]
    result = {}
    answer = None
    for index in (False, True):
        writes, reads = [], []
        for _ in range(5):
            start = perf_counter_ns()
            outgoing, incoming = {}, {}
            for src, dst in links:
                outgoing.setdefault(src, set()).add(dst)
                if index:
                    incoming.setdefault(dst, set()).add(src)
            writes.append((perf_counter_ns() - start) / 1000)
            start = perf_counter_ns()
            if index:
                choice = [sorted(incoming.get(k, ()), reverse=True)[:3] for k in queries]
            else:
                choice = [sorted((x for x, f in outgoing.items() if k in f), reverse=True)[:3] for k in queries]
            reads.append((perf_counter_ns() - start) / 1000)
            if answer is None:
                answer = choice
            assert answer == choice
        result['indexed' if index else 'scan'] = {
            'build_us': round(median(writes),1), 'read_us': round(median(reads),1),
            'stored_endpoint_refs': (1+int(index)) * len(links)}
    return dict(people=n, queries=n, links=len(links), **result)


if __name__ == '__main__':
    print(json.dumps([compare(n) for n in (150, 1000)], indent=2))
