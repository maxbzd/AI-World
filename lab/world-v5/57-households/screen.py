"""Static, keyboard-friendly comparison. No web server, CDNs, scripts or raw HTML from R6."""
from collections import Counter
from datetime import date, timedelta
from html import escape

NAMES = ["", "Саша", "Женя", "Валя", "Лёля", "Шура", "Ника", "Мира", "Тоша"]
LABELS = {"music": "Репетиция", "drawing": "Рисование", "walk": "Прогулка",
          "chores": "Домашнее дело", "relax": "Отдых", "series": "Сериал",
          "message": "Сообщение", "sleep": "Сон", "invite": "Приглашение",
          "exercise": "Тренировка", "socialize": "Общение"}
METRICS = [
    ("completed", "Закрыто дел"), ("asked", "Доставлено просьб"),
    ("accepted", "Получено согласий"), ("done", "Выполнено обещаний"),
    ("thanked", "Дошло благодарностей"), ("declined", "Добровольных отказов"),
    ("busy", "Занято / планы"), ("unfulfilled", "Не исполнено после согласия"),
    ("withdrawn_invite", "Отменено до приглашения"),
    ("met", "Встреч с двумя явками"), ("clear_met", "Из них без накладок"),
    ("missed", "Сорвались"), ("future", "Назначено за пределами опыта"),
    ("rest", "Отдых · мин"), ("hobby", "Хобби · мин"), ("returns", "Повторных дней хобби"),
    ("chat", "Координация · мин"), ("max_load", "Макс. быт + переписка · мин"),
    ("peak_week", "Пик помощи за 7 дней"), ("repeat_pair", "Повторов пары в одном направлении"),
    ("action_minor", "Списания действий · ₴"), ("living_costs", "Жильё и еда · ₴"),
    ("consumption", "Повседневные покупки · ₴"), ("child_costs", "На ребёнка · ₴"),
    ("native_meeting_overlap", "Накладок в обычных встречах"),
    ("clash", "Новых пересечений слотов"), ("potential_double", "Риск двойного дела"),
    ("kin_pair", "Ошибок родства R6"),
]

STYLE = """
*{box-sizing:border-box}body{margin:0;color:#e9eee8;background:#101a1b;font:16px/1.5 system-ui,sans-serif}
main{width:min(100%,1030px);margin:auto;padding:clamp(14px,4vw,42px)}
h1,h2,p{margin:.35em 0}h1{font:clamp(2rem,6vw,3.7rem)/1.12 Georgia,serif;letter-spacing:-.03em}
h2{font-size:1.2em}header{padding-bottom:18px}header small{color:#86d5ba;letter-spacing:.12em}
p,small{color:#b8c9c6}details,section,article{border:1px solid #364a48;background:#162324;border-radius:14px;padding:16px;margin:12px 0}
article{margin:0;background:#213331;border:none}article strong{display:block;font-size:1.55rem}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,168px),1fr));gap:9px}
summary{cursor:pointer;font-weight:650}a,summary::marker,em{color:#8ee4c3}summary:hover,a:hover{color:white}
table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid #334745;padding:7px 8px;font-size:.9rem;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th:first-child{position:sticky;left:0;background:#162324;white-space:normal;max-width:11rem}
td.selected{background:#203d37;color:#b0efd4}td.bad,.bad{color:#ffb190}.scroll{overflow:auto;margin:12px 0}
ol{padding-left:1.4rem}li{padding:6px;overflow-wrap:anywhere}li small{display:block}
:focus-visible{outline:3px solid #f9ba8d;outline-offset:3px}.ok{color:#9ae4c6}
@media(max-width:600px){article{padding:11px}.cards{grid-template-columns:1fr 1fr}section,details{padding:12px}
th,td{font-size:.8rem;padding:6px}th:first-child{max-width:7.2rem}}
"""


def fmt(n, money=False):
    return (f"{n / 100:,.2f}" if money else f"{n:,}").replace(",", "\u202f")


def table(labels, rows):
    head = "".join(f'<th scope="col">{label}</th>' for label in labels)
    return (f'<div class="scroll" tabindex="0" role="region" aria-label="{labels[0]}">'
            f'<table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def stamp(day):
    return (date(2019, 1, 1) + timedelta(days=day)).strftime("%d.%m")


def story(s):
    lines = []
    for a in s["events"]:
        day, minute = divmod(a["at"], 1440)
        label = LABELS.get(a.get("subject")) or LABELS.get(a["kind"], a["kind"])
        if a["kind"] == "chores":
            label += " · " + NAMES[a["actor"]]
        text = a["note"]
        if a["kind"] == "exercise" and text.startswith("trained "):
            text = "в зале" if text.endswith("at the gym") else "вне зала"
        elif a["kind"] == "sleep" and text.startswith("slept "):
            text = "выспаться"
        if a["kind"] == "message" and '"' in text:
            text = text.split('"', 1)[1].rstrip('"')
            label = f'{NAMES[a["actor"]]} → {NAMES[a["who"]]}'
        lines.append(f'<li>{escape(label)} · {escape(text)}'
                     f'<small>{stamp(day)} {minute//60:02}:{minute%60:02} · {a["minutes"]} мин · '
                     f'R6 #{a["seq"]}</small></li>')
    work = " / ".join(str(n) for n in s["shifts"])
    return (f'<details><summary>{escape(s["title"])}</summary>'
            f'<p>Мир {s["seed"]} · с {stamp(s["first"])} · работа по дням, мин: {work}.</p>'
            f'<ol>{"".join(lines)}</ol></details>')


def render(report, rows):
    pick, n = report["selected"], report["n"]
    totals, comparison = report["totals"], report["comparison"]
    m = totals[pick]
    green = all(comparison["gates"].values())
    status = "Внутренние пороги пройдены" if green else "Не все пороги пройдены"
    if not report["sample"].startswith("test"):
        status = "Вне основной проверки"
    arms = [pick, *(a for a in sorted(totals) if a != pick)]
    extra = " X · прежний C с редкими приглашениями." if "X" in arms else ""
    caption = "пять вариантов" if "X" in arms else "четыре варианта"
    metrics = []
    for key, label in METRICS:
        money = label.endswith("₴")
        cells = "".join(f'<td class="{"selected" if a == pick else ""}">'
                        f'{fmt(totals[a].get(key,0), money)}</td>' for a in arms)
        metrics.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    summary = table(["Показатель", *arms], metrics)
    stories = "".join(story(s) for s in report["stories"].values())
    people = []
    for i in range(1, 8):
        c = Counter()
        for row in rows:
            if row["arm"] == pick:
                c.update(row["people"][i])
        cells = "".join(f'<td>{fmt(c[k])}</td>' for k in ("help", "received", "load",
                                                          "hobby", "rest", "met"))
        people.append(f'<tr><th scope="row">{NAMES[i]}</th>{cells}</tr>')
    residents = table(["Житель", "Помог", "Получил", "Быт + чат¹", "Хобби¹",
                       "Отдых¹", "Встречи"], people)
    worlds = []
    for r, delta in zip([r for r in rows if r["arm"] == pick], comparison["change"]):
        k = r["metrics"]
        worlds.append(f'<tr><th scope="row">{r["seed"]}</th><td>{delta:+d}</td>'
                      f'<td>{k.get("done",0)}/{k.get("accepted",0)}</td>'
                      f'<td>{k.get("declined",0)}</td><td>{k["met"]}</td></tr>')
    paired = table(["Мир", "Дела к B", "Сделано / обещано", "Отказы", "Встречи"], worlds)
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>После работы · AI World 57</title><style>{STYLE}</style><main>
<header><small>AI WORLD / №57 · ЛАБОРАТОРИЯ</small><h1>После работы</h1>
<p>Киев · {n} миров × {caption} × 60 дней. Семь взрослых и ребёнок.
Отобран вариант <em>{pick}</em>. {status}. Не часть игры.</p></header>
<div class="cards">
<article>Обещания<strong>{m.get("done",0)} / {m.get("accepted",0)}</strong><small>сделано / принято</small></article>
<article>Больше дел<strong>{comparison["wins"]} из {n}</strong><small>миров по сравнению с B</small></article>
<article>Личное время<strong>{m["hobby"]/max(1,totals["B"]["hobby"]):.1%}</strong><small>минут хобби к B</small></article>
<article>Самостоятельно<strong>{m["solo1"]} из {n}</strong><small>миров: у Саши встреча или возврат к хобби</small></article>
</div>
<section><h2>Сравнение вариантов</h2>
<p>A · штатный R6. B · личные планы. C · просьба близкому. D · просьба менее загруженному.{extra}</p>
<p>В календаре {m["due"]} дел. Ядро подтверждает время «заняться домом», но не передачу вещи.
Списания действий включают переводы и не равны потерям.</p>
<small>Слева выбранный вариант. На узком экране таблицы прокручиваются вправо →</small>{summary}
<p>Для встреч нужны две отметки явки. Повтор пары не запускает ответный долг.
Пик нагрузки показан за один мир, суммы — за все. Отдых не включает резерв на сон.</p></section>
<h2>Вечера из журнала · {pick}</h2>{stories}
<details><summary>Нагрузка по людям · {pick}</summary>{residents}
<p>¹ Минуты за {n} миров. У Миры на старте нет связей. Ребёнок не выполняет поручения.</p></details>
<details><summary>Проверка по мирам</summary>{paired}</details>
<p class="bad">Ограничение R6: в штатной симуляции возможна пара между взрослыми
родителем и ребёнком. В этом варианте таких событий: {m.get("kin_pair",0)}. Нужна отдельная проверка ядра.</p>
<p>Показаны события синтетического сценария. Обычная игра не изменена.</p>
</main></html>"""
