"""Generate reproducible public tables and a separate, unlabelled review packet."""
from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path

from ideas import ARMS, BASELINE, BRIDGE, FALSIFY, ORDER, PICK, SKILLS, fingerprint
from source import TOPICS, UNSEEN, check, digest


def compact(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def ident(r):
    return f"{r['seed']}:{r['seq']}"


def intervals(rows, seeds):
    """Resample whole worlds with replacement, including zero-eligibility worlds."""
    worlds = {s: [0, 0, 0, 0, 0] for s in seeds}
    against = "ABDE"
    for row in rows:
        xs = row["arms"]
        w = worlds[row["seed"]]
        w[0] += 1
        for j, a in enumerate(against, 1):
            w[j] += xs["C"]["slots"] - xs[a]["slots"]
    values = list(worlds.values())
    check(0 < len(values) <= 48 and rows, "empty or unregistered experiment")
    bootstrap = {a: [] for a in against}
    for b in range(4096):
        bits = hashlib.shake_256(f"58:world:{b}".encode()).digest(4 * len(values))
        indices = [int.from_bytes(bits[i:i+4], "big") * len(values) >> 32
                   for i in range(0, len(bits), 4)]
        sample = [values[i] for i in indices]
        n = sum(s[0] for s in sample)
        if n:
            for j, a in enumerate(against, 1):
                bootstrap[a].append(sum(s[j] for s in sample) / n)
    results = {}
    for j, a in enumerate(against, 1):
        series = sorted(bootstrap[a])
        delta = [w[j] for w in values if w[0]]
        results[a] = dict(mean=sum(delta) / len(rows), low=series[len(series) // 40],
                          high=series[39 * len(series) // 40], win=sum(d > 0 for d in delta),
                          tie=delta.count(0), loss=sum(d < 0 for d in delta))
    return results


def count(rows, arm):
    xs = [row["arms"][arm] for row in rows]
    offered = [x for x in xs if x["offer"]]
    ok = [x for x in offered if x["legal"]]
    keys = {x["fingerprint"] for x in ok}
    labels = collections.Counter(x["outcome"] for x in xs)
    return dict(offered=len(offered), refused=len(xs)-len(offered), legal=len(ok),
                different=sum(x["fingerprint"] != fingerprint(BASELINE) for x in ok),
                distinct=len(keys), repeats=len(ok)-len(keys), useful=labels["полезно"],
                failed=labels["провал"], unclear=labels["не доказано"],
                displaced=sum(x["displaced"] for x in xs), slots=sum(x["slots"] for x in xs),
                trials=sum(x["tested"] for x in xs) * 8)


def diverse(rows, n):
    """Farthest-first on topic, mechanism, knowledge and topic × procedure."""
    def features(r):
        x = r["arms"]["C"]
        q, p = x["plan"]
        return (r["a"]["need"], q, p, x["fingerprint"],
                *(e["subject"] for e in x["evidence"]))

    chosen = []
    todo = sorted((r for r in rows if r["arms"]["C"]["legal"]),
                  key=lambda r: digest(["examples", ident(r)]))
    while todo and len(chosen) < n:
        def weight(v):
            fv = features(v)
            unused = [all(features(u)[i] != x for u in chosen) for i, x in enumerate(fv)]
            return (unused[3], unused[0], sum(unused[1:3]), sum(unused[4:]))
        chosen.append(max(todo, key=weight))
        todo.remove(chosen[-1])
    return chosen


def examples(rows):
    lines = ["# Карточки для проверки с открытыми источниками", "",
             "Не давать этот файл читателям до сдачи слепого набора. "
             "Первый номер — seed, второй — seq события Propose. Время — игровые минуты. "
             "Источники — игровые занятия автора, перенос навыка на алгоритм — гипотеза.",
             "", "## Разные механизмы C, без отбора по успеху", ""]
    for r in diverse(rows, 10):
        x = r["arms"]["C"]
        lines += [f"### {ident(r)} · {x['offer']['title']}", "",
                  f"Автор №{r['who']} в {r['at']}: {r['a']['need']}. "
                  f"Пропущено на открытом стенде по очереди: {r['open_missed']}/48.", "",
                  x["offer"]["method"], ""]
        for entry, op in zip(x["evidence"], x["plan"], strict=True):
            skill, area = SKILLS[entry["subject"]]
            lines.append(f"* {area}, {skill} ({entry['kind']}, событие {entry['seq']}, "
                         f"время {entry['at']}, {entry['minutes']} мин) → {BRIDGE[op]}.")
        lines += ["", f"Закрытый стенд: {r['arms']['A']['slots']} → {x['slots']} "
                  f"из 72, потеряли место: {x['displaced']}; **{x['outcome']}**.", ""]
    lines += ["## Не прошли отбор", ""]
    choices = []
    for label in ("провал", "не доказано", "судья отклонил", "отказ"):
        for arm in "CB":
            for r in rows:
                x = r["arms"][arm]
                if x["outcome"] == label:
                    choices.append((r, arm, x))
    seen = set()
    selected = []
    for want_new in (True, False):
        for r, arm, x in choices:
            kind = (arm, x["outcome"], x["reason"])
            if len(selected) == 5 or ident(r) in seen or (want_new and kind in seen):
                continue
            seen.update((kind, ident(r)))
            selected.append((r, arm, x))
    for r, arm, x in selected:
        text = x["reason"] or x["offer"]["method"]
        lines += [f"* {ident(r)} · {arm} · {r['a']['need']}. {text} "
                  f"({x['outcome']}; {r['arms']['A']['slots']} → {x['slots']}, "
                  f"вытеснено {x['displaced']})."]
    return "\n".join(lines) + "\n"


def blind(rows):
    """Balanced A/B/C; textual formatting identical, outcomes excluded."""
    candidates = sorted((r for r in rows if all(r["arms"][a]["legal"] for a in "ABC")),
                        key=lambda r: digest(["sample", ident(r)]))
    selected = []
    for topic in TOPICS:
        first = next((r for r in candidates if r["a"]["need"] == topic), None)
        if first:
            selected.append(first)
    selected.extend(r for r in candidates if r not in selected and len(selected) < 12)
    cards, key = [], []
    # Keep the numerical threshold, hide the name of the comparison arm.
    blind_rule = FALSIFY.replace("против очереди", "против скрытого эталона")
    for r in selected:
        for arm in "ABC":
            q, p = r["arms"][arm]["plan"]
            need = r["a"]["need"]
            tag = digest(["blind", ident(r), arm])[:12]
            cards.append((tag, need, TOPICS[need][1], f"{ORDER[q]}; {PICK[p]}.", blind_rule))
            key.append((tag, ident(r), arm))
    check(len({c[0] for c in cards}) == len(cards), "blind ID collision")
    header = "ID\tПотребность\tРесурс 6×6\tПравило\tКритерий\tНеобычно\tПроверяемо\tПолезно\tВозражение"
    packet = "\n".join([header] + ["\t".join(c) + '\t""\t""\t""\t""' for c in sorted(cards)]) + "\n"
    answer = "\n".join("\t".join(x) for x in sorted(key)) + "\n"
    return packet, answer


def ledger(rows):
    """Compact source links and results, no notes, names or user saves."""
    columns = ["seed:seq", "author", "minute", "need", "stock-skill", "track", "pool", "missed"]
    for a in ARMS:
        columns.extend(f"{a}-{k}" for k in ("plan", "slots", "lost", "source") if
                       (k != "source" or a in "BC"))
    output = ["\t".join(columns)]
    for r in rows:
        fields = [ident(r), r["who"], r["at"], TOPICS[r["a"]["need"]][0],
                  r["a"]["field"], r["a"]["track"], r["capacity"], r["open_missed"]]
        for a in ARMS:
            x = r["arms"][a]
            plan = "/".join(x["plan"]) if x["plan"] else "-"
            fields.extend([plan if x["legal"] is not False else "!" + plan, x["slots"], x["displaced"]])
            if a in "BC":
                fields.append(";".join(f"{e['seq']}:{e['at']}:{e['kind']}:{e['subject']}:{e['minutes']}"
                                       for e in x["evidence"]) or "-")
        check(len(fields) == len(columns), "broken ledger")
        output.append("\t".join(map(str, fields)))
    return "\n".join(output) + "\n"


def club_ledger(trials):
    header = "seed\tsource\tmode\tarm\tseats\tattempts\tbooked\tattended\tinitial\tend"
    lines = [header]
    for t in trials:
        row = (t["seed"], ":".join(map(str, t["source"])), t["mode"], t["arm"],
               ",".join(map(str, t["seats"])), t["attempts"], t["booked"], t["attended"],
               t["initial"], t["end"])
        lines.append("\t".join(map(str, row)))
    return "\n".join(lines) + "\n"


def summary(data):
    rows, logs = data["cases"], data["logs"]
    seeds = [j["seed"] for j in logs]
    diffs = intervals(rows, seeds)
    counts = {a: count(rows, a) for a in ARMS}
    gate = (not data["development"] and min(counts[a]["legal"] for a in "BC") >= 60
            and min(diffs[a]["low"] for a in "BD") > 0 and diffs["E"]["mean"] >= 0)
    out = ["# Проверка №58 · " + ("разработка" if data["development"] else "контроль"), "",
           f"База `{data['base']}`. Семена {min(seeds)}…{max(seeds)}. "
           f"Миров: {len(seeds)}, пустых для сравнения: {sum(not j['selected'] for j in logs)}. "
           f"Событий: {sum(j['events'] for j in logs)}. Propose: {sum(j['proposals'] for j in logs)}. "
           f"Подходят: {len(rows)}.", "",
           f"Пакет перед открытием теста: `{data['offer_hash']}`. "
           f"SHA-256 полного воспроизводимого журнала опыта: `{digest(data)}`.", "",
           "## Раздельные критерии", "",
           "|Рука|Подано|Отказ|Допущено и проверено|Не как A|Различных|Повторов|Открытых прогонов поиска|",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for a, m in counts.items():
        out.append(f"|{a}|{m['offered']}|{m['refused']}|{m['legal']}|{m['different']}|"
                   f"{m['distinct']}|{m['repeats']}|{m['trials']}|")
    out += ["", "Не как A — только отличие поведения процедуры на 96 фиксированных пробах. "
            "Повторы — сверх первого такого отпечатка, даже в другой теме. "
            "Проверка включает штатное решение Propose и общий стенд с порогом, не оценку человека. "
            "В карточке, а не только в обвязке, порог буквально записан во всех новых процедурах, "
            "в A нет нашего числового порога.", "",
            "|Рука|Пар|К A|Полезно ≥+3|0…+2|Провал <0|Вытеснено|",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for a, m in counts.items():
        out.append(f"|{a}|{m['slots']}|{m['slots']-counts['A']['slots']:+d}|{m['useful']}|"
                   f"{m['unclear']}|{m['failed']}|{m['displaced']}|")
    out += ["", f"Из {len(rows)*72} мест; точный максимум на этих графах "
            f"{sum(r['ceiling'] for r in rows)}. При отказе и недопуске берём A, "
            "не записывая это как проверенную идею. Причины отказов C: "
            + ", ".join(f"{k}: {v}" for k, v in collections.Counter(
                r["arms"]["C"]["reason"] for r in rows if r["arms"]["C"]["reason"]).items()) + ".",
            "", "## C против остальных: пар на сюжет из 72", "",
            "|Разность|Средняя|95% по мирам|Миры лучше / равно / хуже (непустые)|",
            "|---|---:|---:|---:|"]
    for a, d in diffs.items():
        out.append(f"|C−{a}|{d['mean']:+.3f}|[{d['low']:+.3f}, {d['high']:+.3f}]|"
                   f"{d['win']} / {d['tie']} / {d['loss']}|")
    out += ["", "Допуск C по протоколу: **" + ("да" if gate else "нет") + "**.", "",
            "## Все области, ★ — сочетания вне разработки", "",
            "|Участники|Сюжетов|C проверено|C полезно|C хуже|A пар|C пар|",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for need, (audience, _) in TOPICS.items():
        subset = [r for r in rows if r["a"]["need"] == need]
        cm = count(subset, "C")
        out.append(f"|{audience}{' ★' if need in UNSEEN else ''}|{len(subset)}|{cm['legal']}|"
                   f"{cm['useful']}|{cm['failed']}|{count(subset,'A')['slots']}|{cm['slots']}|")
    out += ["", "## Клуб: реальные шаги ядра на новых управляемых мирах", "",
            "|Попытки|Рука|Миров|Приглашений|Согласий|Встретились|Минут приглашавших|",
            "|---|---|---:|---:|---:|---:|---:|"]
    for mode in ("all", "equal"):
        for a in ARMS:
            trials = [m for m in data["meetings"] if m["arm"] == a and m["mode"] == mode]
            sent, yes, attended = (sum(x[k] for x in trials) for k in ("attempts", "booked", "attended"))
            out.append(f"|{mode}|{a}|{len(trials)}|{sent}|{yes}|{attended}|{10*sent}|")
    return "\n".join(out) + "\n"


def write(data, out):
    packet, answer = blind(data["cases"])
    files = {"report.md": summary(data), "examples.md": examples(data["cases"]),
             "ledger.tsv": ledger(data["cases"]), "club.tsv": club_ledger(data["meetings"]),
             "blind.tsv": packet, "key.tsv": answer, "trace.json": compact(data) + "\n"}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    for file, body in files.items():
        (out / file).write_text(body, encoding="utf8", newline="\n")
    print(files["report.md"])
