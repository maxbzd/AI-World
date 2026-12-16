"""Deterministic policy counterfactual, no network and no game code."""
import collections
import random

def compare(trace, cap, policy):
    history = collections.deque()
    accepted = denied = violations = 0
    for t, requests in trace:
        while history and history[0][0] <= t - 10:
            history.popleft()
        usage = sum(n for at, n in history if policy == 'rolling' or at // 10 == t // 10)
        served = requests if policy == 'off' else min(requests, cap - usage)
        assert 0 <= served <= requests
        accepted += served
        denied += requests - served
        history.append((t, served))
        violations += sum(n for _, n in history) > cap
    return accepted, denied, violations

def trace(seed, cap):
    rng = random.Random(seed)
    return [(9, cap), (10, cap), (15, 1), (19, cap),
            (20, cap), (30, 4_294_967_295)] + [
                (m, rng.randint(0, cap//2)) for m in range(40, 100)]

if __name__ == '__main__':
    for seeds in [range(106001, 106004),range(106101,106109),range(106201,106205)]:
        for cap in [8,32]:
            for policy in ['off','fixed','rolling']:
                outcomes=[compare(trace(s, cap),cap,policy) for s in seeds]
                total = tuple(map(sum, zip(*outcomes)))
                if policy == 'rolling':
                    assert total[2] == 0
                else:
                    assert total[2] > 0
                print(seeds.start, cap, policy, *total)
