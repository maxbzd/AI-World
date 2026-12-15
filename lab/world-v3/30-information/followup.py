"""New series for lineage uncertainty and time reservations. Standard library only."""

import argparse
from collections import Counter
from dataclasses import replace
from random import Random
from statistics import mean
from time import monotonic

from example import HERE
from local import CALL_MINUTES, Client, History, Version, forecast
from network import EARLY, END, LATE, SHOP, START, build
from provenance import Envelope, predict
from report import calibration, fraction, interval
from stamp_channel import StampChannel
from trial import score, simulate

MODES = ("count", "sources", "cohort", "bounded", "linked", "sources-reserve", "linked-reserve")
STRESS_MODES = MODES[:5]
DISCLOSURE = (.0, .70, 1.)


def legacy(method):
    def infer_at(client, question, at, inbox, checks):
        return forecast(client, question, at, tuple(p.read for p in inbox), method, checks)
    return infer_at


def strategy(mode):
    if mode not in MODES:
        raise ValueError("unknown strategy")
    name = mode.removesuffix("-reserve")
    if name in STRESS_MODES[:3]:
        return legacy(name)

    def lineage(client, question, at, inbox, checks):
        return predict(client, question, at, inbox, checks, use_stamps=name == "linked")
    return lineage


def infer(mode, client, at, inbox):
    return strategy(mode)(client, SHOP, at, inbox, ())


def counterfactual(world, c, packets, mode, *, without_fix=None):
    if without_fix is not None:
        packets = tuple(p for p in packets if p.read.uid not in without_fix)
    return simulate(c, SHOP, world.facts, packets, strategy(mode),
                    reserve=mode.endswith("-reserve"))


def pair_views(name: str, chance: float, *, reissued=False):
    """An observational equivalence check, not data chosen from the main series."""
    rng = Random(name)
    actual = rng.random() < .50
    opened = actual ^ (rng.random() > .65)
    p = Client(100, tuple(History(i, START - 1, rng.randrange(5, 11), 10) for i in (11, 12)))
    scenarios = []
    for shared in (True, False):
        t = StampChannel(name, chance)
        t.publish("a", 1, Version(SHOP, START, opened, 1, 1))
        if not shared:
            t.publish("b", 2, Version(SHOP, START, opened, 2, 2))
        t.send("a", "r11", 1, 11, START + 3, "read")
        t.send("a" if shared else "b", "r12", 1 if shared else 2, 12, START + 4, "read")
        for who in (11, 12):
            t.send(f"r{who}", f"p{who}", who, p.uid, START + who - 1, "read",
                   attribution="byline")
        a, b = t.envelopes((p.uid,), EARLY)[p.uid]
        if reissued:
            # Changing the issue date makes this another version and breaks the stamp binding.
            b = Envelope(replace(b.read, claim=replace(b.read.claim, issued=START + 1)))
        assert (t.root(a.read.uid) == t.root(b.read.uid)) == shared
        scenarios.append((a, b))
    assert tuple(x.read for x in scenarios[0]) == tuple(x.read for x in scenarios[1])
    return p, actual, *scenarios


def stress(n=256):
    data = Counter()
    for i in range(n):
        for chance in DISCLOSURE:
            for reissued in (False, True):
                person, actual, shared, independent = pair_views(
                    f"lineage-pairs/{i}", chance, reissued=reissued)
                key = (chance, reissued)
                data[key, "n"] += 1
                data[key, "signed"] += sum(p.attestation is not None for p in independent)
                data[key, "both"] += all(p.attestation is not None for p in independent)
                for arm in STRESS_MODES:
                    s = infer(arm, person, EARLY, shared)
                    d = infer(arm, person, EARLY, independent)
                    data[key, arm, "over"] += len(s.evidence) > 1
                    data[key, arm, "under"] += len(d.evidence) < 2
                    data[key, arm, "sure_wrong"] += abs(s.p_open - actual) >= .8
                    if not any(p.attestation for p in shared + independent) and s != d:
                        raise AssertionError("unobservable difference")
    return data


def sample(world):
    trace = world.trace
    local = trace.envelopes((c.uid for c in world.clients), END)
    fixes = frozenset(uid for uid in trace.nodes if trace.root(uid) == "fix")
    mailbox = Counter(n.recipient for n in trace.nodes.values()
                      if n.state == "mail" and n.at <= END)
    data, outcomes = Counter(worlds=1), {}
    for c in sorted(world.clients, key=lambda c: c.uid):
        packets = local[c.uid]
        data["readers"] += bool(packets)
        data["packets"] += len(packets)
        data["stamped"] += sum(e.attestation is not None for e in packets)
        data["mail"] += mailbox[c.uid]
        visible_fix = [m for m in packets if m.at <= LATE and m.read.uid in fixes]
        data["read_fix"] += bool(visible_fix)
        data["readers_with_stamps"] += any(e.attestation is not None for e in packets)
        for arm in MODES:
            standard = counterfactual(world, c, packets, arm)
            omitted = counterfactual(world, c, packets, arm, without_fix=fixes)
            outcomes[c.uid, arm] = standard, omitted
            for d in standard:
                score(data, arm, d)
                data[arm + ".reserve"] += d.reserved
                data[arm + ".unanswered"] += d.tried and d.actual is None
            full, no_fix = standard[-1], omitted[-1]
            if standard[0] != omitted[0] or (not visible_fix and full != no_fix):
                raise AssertionError("fix influenced unavailable decisions")
            data[f"{arm}.changed"] += full.choice != no_fix.choice
            if full.actual is not None and any(m.read.claim.opened == full.actual for m in visible_fix):
                data[f"{arm}.defined_fix"] += 1
                data[f"{arm}.better_fix"] += full.loss < no_fix.loss
                data[f"{arm}.worse_fix"] += full.loss > no_fix.loss
        for arm in ("sources", "linked"):
            incoming = outcomes[c.uid, arm + "-reserve"][0]
            legacy_run = outcomes[c.uid, arm][0]
            for new, old in zip(incoming, legacy_run):
                if new.loss is not None:
                    data[arm + ".better_policy"] += new.loss < old.loss
                    data[arm + ".worse_policy"] += new.loss > old.loss
    return data, local, outcomes


def series(split, count, clustered):
    for i in range(count):
        name = f"{split}/{i}"
        a = build(name, clustered, transport=StampChannel(name, .70))
        b = build(name, clustered, transport=StampChannel(name, .70))
        observed = sample(a)
        replay = sample(b)
        if (observed != replay or a.trace.nodes != b.trace.nodes or a.facts != b.facts
                or a.clients != b.clients or a.potential != b.potential):
            raise AssertionError(f"A/A mismatch: {name}")
        yield observed[0]


def summary(rows, title):
    t = sum(rows, Counter())
    known = t["sources.known"]
    lines = [
        f"## {title} · {len(rows)} миров, {len(rows)} A/A совпали",
        "",
        f"На вариант: {known + t['sources.unknown']} решений, {known} известных. "
        f"Метка у {fraction(t['stamped'], t['packets'])} прочтений; "
        f"хотя бы одна есть у {fraction(t['readers_with_stamps'], t['readers'])} читателей. "
        f"{t['mail']} отдельных экземпляров в ящике остались непрочитанными. "
        f"Поправку к решению прочли {t['read_fix']} клиентов.",
        "",
        "| Метод | Brier | ECE | мин/реш. | звонки (мин) | добавлено reserve | без ответа | "
        "изм. вторых решений | меньше/больше потерь от верной поправки |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    def world_average(row, arm, metric):
        return row[f"{arm}.{metric}"] / row[f"{arm}.known"]

    for arm in MODES:
        _, ece = calibration(t, arm)
        b = mean(world_average(r, arm, "brier") for r in rows)
        loss = mean(world_average(r, arm, "loss") for r in rows)
        count = t[arm + ".calls"]
        changed = t[arm + ".changed"]
        better, worse, eligible = (t[f"{arm}.{k}"] for k in
                                    ("better_fix", "worse_fix", "defined_fix"))
        lines.append(f"| {arm} | {b:.5f} | {ece:.4f} | {loss:.3f} | "
                     f"{count} ({count * CALL_MINUTES}) | {t[arm + '.reserve']} | "
                     f"{t[arm + '.unanswered']} | {fraction(changed, 16 * len(rows))} | "
                     f"{better}/{worse} из {eligible} |")
    lines += ["", "Парные разности по миру (95%), отрицательное число лучше:", ""]
    for a, b in (("linked", "sources"), ("linked", "bounded"), ("cohort", "sources"),
                 ("sources-reserve", "sources"), ("linked-reserve", "linked")):
        ds = {metric: [world_average(r, a, metric) - world_average(r, b, metric)
                      for r in rows] for metric in ("brier", "loss")}
        extra = ""
        if a.endswith("-reserve"):
            k1, k2 = t[b + ".better_policy"], t[b + ".worse_policy"]
            extra = f" Индивидуальные потери ниже/выше: {k1}/{k2} из {known}."
        lines.append(f"* {a} минус {b}: Brier {interval(ds['brier'])}, "
                     f"минуты {interval(ds['loss'])}; дороже в "
                     f"{sum(x > 0 for x in ds['loss'])} мирах.{extra}")
    return "\n".join(lines)


def paired_summary():
    tab = stress()
    lines = [
        "## Две одинаковые локальные записи, разные причины",
        "",
        "Независимая от основной серии проверка механизма: 256 исходных пар для каждого "
        "условия. Пара с общим корнем и без него, не 512 независимых стартов на условие.",
        "",
        "| Метка на ребре | Переиздание | Обе метки видны | Метод | Общий пересказ "
        "принят дважды | Независимые недоучтены | Уверенная ошибка (общий) |",
        "|---|---|---:|---|---:|---:|---:|",
    ]
    for chance in DISCLOSURE:
        for reissued in (False, True):
            key = (chance, reissued)
            n = tab[key, "n"]
            for arm in STRESS_MODES:
                over, under, wrong = (tab[key, arm, k] for k in ("over", "under", "sure_wrong"))
                lines.append(f"| {chance:.0%} | {'да' if reissued else 'нет'} | "
                             f"{tab[key, 'both']}/{n} | {arm} | {over}/{n} | {under}/{n} | {wrong}/{n} |")
    return "\n".join(lines)


def report(pilot=False):
    parts = ["# №30 · Повторная оценка"]
    if pilot:
        parts.append(summary(list(series("lineage-pilot", 32, False)), "Пилот"))
    else:
        parts.append(summary(list(series("lineage-test", 256, False)), "Смешанная сеть"))
        parts.append(summary(list(series("lineage-transfer", 256, True)), "Два района"))
        parts.append(paired_summary())
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--pilot", action="store_true")
    args.add_argument("--check", action="store_true")
    args.add_argument("--time", action="store_true", help="print runtime on stderr")
    flags = parser.parse_args()
    start = monotonic()
    data = report(flags.pilot)
    if flags.check:
        if (HERE / "FOLLOWUP-RESULTS.md").read_text(encoding="utf-8") != data:
            raise SystemExit("reproduction mismatch: FOLLOWUP-RESULTS.md")
        print("OK: FOLLOWUP-RESULTS.md")
    else:
        print(data, end="")
    if flags.time:
        import sys
        print(f"{monotonic() - start:.3f} s", file=sys.stderr)
