"""Pre-registered contrasts. No individual responses or latent truth are sent to the digest."""
from collections import Counter
from pathlib import Path
import csv
import json
import random
from statistics import mean, median

from audit import check

ARMS = "ADMRFTNPU"
LABELS = {"A":"Очередь", "D":"Меньше вариантов", "M":"Обмен", "R":"С фильтром",
          "F":"D бесплатно", "T":"D + преподаватель", "N":"Только своя проба",
          "P":"M бесплатно", "U":"Открытые по цели"}
CONTRASTS = ["MD", "DA", "RM", "DF", "DT", "MP", "UN", "UD"]


def totals(outcome):
    people = outcome["people"]
    return dict(sales=sum(p.get("reply") == "sale" for p in people),
                tutor=sum(p.get("reply") == "other" for p in people),
                refused=sum(p.get("reply") == "refuse" for p in people),
                adopted=sum(bool(p["firm"]) for p in people),
                matched=sum(p["matched"] for p in people),
                passed=sum(p["passed"] for p in people),
                spend=sum(p["charge"] for p in people),
                minutes=sum(p["minutes"] for p in people), stopped=len(outcome["stops"]),
                sources=outcome["links"], gain=round(sum(p["gain"] for p in people), 8))


def contrast(pairs):
    """Average of paired changes per resident, resampling entire six-resident worlds."""
    differences = [sum(line)/6 for line in pairs]
    rng = random.Random(69)
    distribution = sorted(sum(rng.choices(differences, k=len(pairs))) / len(pairs)
                          for _ in range(4096))
    changes = Counter((x > 0) - (x < 0) for world in pairs for x in world)
    return (mean(differences), distribution[102], distribution[-103],
            changes[1], changes[0], changes[-1])


def differences(rows, left, right):
    return [[round(x["gain"]-y["gain"], 8)
             for x, y in zip(r["outcomes"][left]["people"], r["outcomes"][right]["people"], strict=True)]
            for r in rows]


def line(values):
    return "| " + " | ".join(map(str, values)) + " |"


def report(rows):
    lines = ["# Сравнение внутри вымышленных миров R6", "",
             "В последней колонке — среднее изменение эффективного навыка **исходной** задачи "
             "на одного заявителя, а не разность относительно контроля. Прошёл — запись Step.passed, "
             "не факт принятия команды. Минуты и платежи — для заявителей после разделения миров. "
             "Пропуск не тождественен записанному отказу. Единственное строгое равенство покупок "
             "и суммарных расходов требуется для D и M.", ""]
    for group in dict.fromkeys(r["group"] for r in rows):
        block = [r for r in rows if r["group"] == group]
        name = {"main": "Основная серия", "unseen": "Два отложенных сочетания",
                "owner": "Проверка владельца", "dev": "Отладка"}[group]
        lines += [f"## {name} · миров: {len(block)}, заявок: {6*len(block)}", "",
                  "| Выбор | Билет | Репетитор | Отказ | Adopt | По цели | Прошёл | ₴ | Мин | Stop | Прирост |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for arm in ARMS:
            t = Counter()
            for r in block:
                data = totals(r["outcomes"][arm])
                del data["sources"]
                t.update(data)
            lines.append(line([arm+" · "+LABELS[arm], t["sales"], t["tutor"], t["refused"],
                               t["adopted"], t["matched"], t["passed"], f"{t['spend']/100:.2f}",
                               t["minutes"], t["stopped"], f"{t['gain']/len(block)/6:+.5f}"]))
        lines += ["", "| Сравнение | Δ/чел. | 95% по мирам | Лучше | Поровну | Хуже |",
                  "|---|---:|---:|---:|---:|---:|"]
        for a, b in CONTRASTS:
            effect, lo, hi, up, tie, down = contrast(differences(block, a, b))
            lines.append(line([a+"−"+b, f"{effect:+.5f}", f"[{lo:+.5f}; {hi:+.5f}]", up, tie, down]))
        lines += ["", "| Тема | Миры | M−D | D−F | D−T | U−N |", "|---|---:|---:|---:|---:|---:|"]
        for topic in dict.fromkeys(r["topic"] for r in block):
            sub = [r for r in block if r["topic"] == topic]
            effect = [sum(map(sum, differences(sub, a, b)))/len(sub)/6
                      for a, b in ["MD", "DF", "DT", "UN"]]
            lines.append(line([topic, len(sub), *(f"{d:+.5f}" for d in effect)]))
        docs = [d for r in block for d in r["papers"]]
        published = [d for d in docs if "published" in d]
        verdicts = Counter(d["status"] for d in published)
        false = sum(not d["sound"] for d in published)
        false_yes = sum(not d["sound"] and d["status"] == "confirmed" for d in published)
        false_no = sum(d["sound"] and d["status"] == "refuted" for d in published)
        spent = sum(d["cost"] for d in docs)
        minutes = sum(d["minutes"] for d in docs)
        setup = sum(d["setup"] for d in published)
        votes = [review for d in docs for review in d["reviews"]]
        lines += ["", f"До ветвления опубликовано {len(published)}/{len(docs)}, "
                  f"проверок {len(votes)}. Подтверждено {verdicts['confirmed']}, "
                  f"не проверено до порога {verdicts['unverified']}, спорных {verdicts['disputed']}, "
                  f"опровергнуто {verdicts['refuted']}. Игровой скрытый флаг ложен у {false} "
                  f"работ, среди подтверждённых таких {false_yes}; ошибочно опровергнуто {false_no}.",
                  "", f"Исследование (от Propose до Register): ₴{spent/100:.2f}, {minutes} мин; "
                  f"проверки: ₴{120*len(votes)}, {120*len(votes)} мин; "
                  f"подготовка мастерских из касс: ₴{setup/100:.2f}. "
                  "Не включены создание фирм, выставление товаров и сон.",
                  ""]
        lines += ["| Выбор | Освоено ложных | Спорных или опровергнутых | Остановок после продажи | Изменился успех шага против N |",
                  "|---|---:|---:|---:|---:|"]
        for arm in "DMRU":
            false_used = adverse_used = ended = changed = 0
            for r in block:
                o = r["outcomes"][arm]
                for p, n in zip(o["people"], r["outcomes"]["N"]["people"], strict=True):
                    changed += p["passed"] != n["passed"]
                    if p["firm"]:
                        paper = r["papers"][p["firm"]-1]
                        false_used += not paper["sound"]
                        adverse_used += paper["status"] in {"disputed", "refuted"}
                ended += sum(any(p.get("reply") == "sale" and p["firm"] == int(k)
                                 for p in o["people"]) for k in o["stops"])
            lines.append(line([arm, false_used, adverse_used, ended, changed]))
        lines += ["", "Считаем освоения, не уникальные работы. Ложность определяется скрытым флагом игры "
                  "после опыта; спорность и опровержение видны до решения. Показатели пересекаются.", ""]
        for arm, free in ["DF", "MP"]:
            delta = differences(block, arm, free)
            paid = [v for row, world in zip(block, delta)
                    for p, v in zip(row["outcomes"][arm]["people"], world) if p["charge"]]
            typical = f" Медиана {median(paid):+.5f}." if paid else ""
            lines += [f"{arm}−{free} только у покупателей: из {len(paid)} "
                      f"лучше {sum(n>0 for n in paid)}, поровну {paid.count(0)}, "
                      f"хуже {sum(n<0 for n in paid)}.{typical}", ""]
    links = [x["links"] for r in rows for x in r["outcomes"].values()]
    checked = all(n is not None for n in links)
    lines.append(f"№46: {sum(links)} проверенных ссылок на записи в {len(links)} копиях."
                 if checked else "Читатель №46 не запускался.")
    return "\n".join(lines)+"\n"


def tables(rows):
    pairs, papers = [], []
    for r in rows:
        base = dict(group=r["group"], seed=r["seed"], topic=r["topic"])
        for arm in ARMS:
            outcome = r["outcomes"][arm]
            pairs.append(dict(**base, arm=arm, **totals(outcome), events=outcome["events"],
                              choices="".join(str(x["firm"] or "-") for x in outcome["people"]),
                              deltas=",".join(str(x["gain"]) for x in outcome["people"]),
                              root=r["menu"]["root"], digest=outcome["end"], journal=outcome["hash"]))
        for doc in r["papers"]:
            papers.append(dict(**base, idea=doc["id"], field=doc["field"], attempts=len(doc["steps"]),
                               cost=doc["cost"], published=doc.get("published"),
                               registered=doc.get("registered"),
                               replication=";".join(f"{n}:{who}:{y}" for n, who, y in doc["reviews"]),
                               status=doc.get("status"), workshop=doc.get("workshop"),
                               setup=doc.get("setup")))
    return {"pairs.tsv": pairs, "papers.tsv": papers}


def write(path: Path, results):
    check(bool(results), "empty series")
    path.mkdir(parents=True)
    for name, records in tables(results).items():
        with (path/name).open("x", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, records[0].keys(), delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
    with (path/"trace.jsonl").open("x", encoding="utf8", newline="") as stream:
        for r in results:
            print(json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False), file=stream)
    (path/"report.md").write_text(report(results), encoding="utf8", newline="")
