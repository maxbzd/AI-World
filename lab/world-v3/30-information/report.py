"""Reproduce all summaries, including unfavourable outcomes; never write a save."""

import argparse
from collections import Counter
from math import sqrt
from statistics import mean, stdev

from example import HERE, timeline
from local import CALL_MINUTES
from trial import ARMS, macro, run


def fraction(a, b):
    return f"{a}/{b} ({a / b:.2%})" if b else "0/0 (нет данных)"


def interval(values):
    center = mean(values)
    half = 1.96 * stdev(values) / sqrt(len(values))
    return f"{center:.5f} [{center - half:.5f}; {center + half:.5f}]"


def ratio_ci(rows, x, y):
    """Delta method for a ratio of sums, clustering by initial world."""
    den = mean(r[y] for r in rows)
    if not den:
        return "н/д"
    ratio = mean(r[x] for r in rows) / den
    residuals = [r[x] - ratio * r[y] for r in rows]
    half = 1.96 * stdev(residuals) / (sqrt(len(rows)) * den)
    return f"[{ratio - half:.4f}; {ratio + half:.4f}]"


def contrast(rows, metric, baseline):
    return [row[f"sources.{metric}"] / row["sources.known"]
            - row[f"{baseline}.{metric}"] / row[f"{baseline}.known"] for row in rows]


def calibration(total, arm):
    cells, gap = [], 0.
    for i in range(5):
        key = f"{arm}.{i}."
        n, p, yes = (total[key + field] for field in ("n", "p", "open"))
        gap += abs(p - yes)
        cells.append(f"{n}: {p / n:.3f}/{yes / n:.3f}" if n else "·")
    return cells, gap / total[f"{arm}.known"]


def table(rows, name):
    t = sum(rows, Counter())
    per_arm = t["second"] * 2
    lines = [
        f"## {name} · {len(rows)} миров, {len(rows)} A/A совпали",
        "",
        f"На вариант: {per_arm} решений, из них {t['sources.known']} с исходом, "
        f"{t['sources.unknown']} неизвестных. Охват к +20: "
        f"{fraction(t['early_reach'], t['potential'])}, к +80: "
        f"{fraction(t['reach'], t['potential'])}.",
        "",
        "| Вариант | Brier до окна звонка | Brier | ECE | мин/реш. | зря ездили | "
        "звонки (мин) | ехать / другой / ждать |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    bins = []
    for arm in ARMS:
        cells, ece = calibration(t, arm)
        bins.append(f"| {arm} | " + " | ".join(cells) + " |")
        calls = t[arm + ".calls"]
        actions = " / ".join(str(t[f"{arm}.{k}"]) for k in ("visit", "alternative", "defer"))
        lines.append(f"| {arm} | {macro(rows, arm, 'before'):.5f} | "
                     f"{macro(rows, arm, 'brier'):.5f} | {ece:.4f} | "
                     f"{macro(rows, arm, 'loss'):.3f} | {t[arm + '.wasted']} | "
                     f"{calls} ({calls * CALL_MINUTES}) | {actions} |")
    lines += ["", "Разность средних миров (sources минус контроль); 95% интервал:", ""]
    for baseline in ("count", "silent", "no_fix", "no_call", "cohort"):
        ds = contrast(rows, "brier", baseline)
        minutes = contrast(rows, "loss", baseline)
        lines.append(f"* {baseline}: Brier {interval(ds)}, хуже в {sum(d > 0 for d in ds)} "
                     f"мирах; минуты {interval(minutes)}.")
    delay = f"{t['delay'] / t['eligible']:.2f}" if t["eligible"] else "н/д"
    lines += [
        "",
        f"Поправка выпущена в {t['correction_worlds']} мирах: {t['error']} ошибок, "
        f"{t['stale']} устаревших. Среди читателей первой версии: "
        f"{fraction(t['received'], t['eligible'])} прочли поправку к +80, "
        f"из них {t['late']} уже после +60. Цензура: {t['eligible'] - t['received']}; "
        f"среднее ограниченное ожидание {delay} мин {ratio_ci(rows, 'delay', 'eligible')}.",
        "",
        f"Без поправки и с ней различаются {fraction(t['changed'], t['second'])} "
        f"вторых решений; по мирам {interval([r['changed'] / r['second'] for r in rows])}. "
        f"Среди всех прочитавших поправку к +60: {fraction(t['changed'], t['seen_fix'])}. "
        f"Интервал для этой доли {ratio_ci(rows, 'changed', 'seen_fix')}. "
        f"Меньше/больше потерь: {t['improved']}/{t['worse']} из {t['known_second']} "
        f"известных вторых исходов. Без звонка отличались бы "
        f"{fraction(t['call_changed'], t['second'])} вторых решений.",
        "",
        "Калибровка: число, средний прогноз / частота открытой мастерской.",
        "",
        "| Вариант | [0;0,2) | [0,2;0,4) | [0,4;0,6) | [0,6;0,8) | [0,8;1] |",
        "|---|---|---|---|---|---|",
        *bins, "",
        f"Скрытый общий источник: {t['masked']} читателей не менее двух версий "
        f"из {sum(r['masked'] > 0 for r in rows)} миров. До звонка, только эта ветвь:", ""
    ]
    for arm in ("count", "sources", "cohort"):
        lines.append(f"* {arm}: лишние источники "
                     f"{fraction(t[arm + '.overcount'], t['masked'])}; уверенная ошибка "
                     f"{fraction(t[arm + '.confident_error'], t['masked'])}.")
    lines += [
        "",
        f"Если пересказчики сдвигают время на 0–2 мин, cohort раздваивает "
        f"корень в {fraction(t['jitter_overcount'], t['masked'])}. Ложное склеивание "
        f"двух согласных независимых свидетельств: sources "
        f"{fraction(t['sources.false_merge'], t['independent'])}, cohort "
        f"{fraction(t['cohort.false_merge'], t['independent'])}.",
    ]
    return "\n".join(lines)


def report(pilot=False):
    parts = ["# Парные прогоны №30"]
    if pilot:
        parts.append(table(run("pilot", 48, False), "pilot · смешанные связи"))
    else:
        parts.append(table(run("test", 256, False), "test · смешанные связи"))
        parts.append(table(run("transfer", 256, True), "transfer · два района с мостом"))
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--pilot", action="store_true")
    options.add_argument("--check", action="store_true")
    flags = parser.parse_args()
    output = report(flags.pilot)
    if flags.check:
        for name, expected in (("RESULTS.md", output), ("TRACE.txt", timeline())):
            if (HERE / name).read_text(encoding="utf-8") != expected:
                raise SystemExit(f"reproduction mismatch: {name}")
            print(f"OK: {name}")
    else:
        print(output, end="")
