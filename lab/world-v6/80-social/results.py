"""Recreate aggregate tables from the matching per-world CSVs."""
import argparse
import csv
import random
from pathlib import Path
from statistics import mean, median

parser = argparse.ArgumentParser()
parser.add_argument('folder', type=Path, nargs='?', default=Path(__file__).resolve().parent)
folder = parser.parse_args().folder
lines = []


def line(text=''):
    lines.append(text)


def group(file):
    with (folder / file).open() as f:
        return list(csv.DictReader(f))


def table(columns, rows):
    line('| ' + ' | '.join(columns) + ' |')
    line('|' + '|'.join('---' for _ in columns) + '|')
    for row in rows:
        line('| ' + ' | '.join(map(str, row)) + ' |')
    line()


def ratio(a, b):
    return f'{a}/{b} · {100*a/b:.1f}%'


def describe(name, title):
    rows = group(name+'.csv')
    assert len(rows) == 48
    seeds = sorted(set(r['seed'] for r in rows))
    assert len(seeds) == 12
    assert all(len({r['initial'] for r in rows if r['seed'] == s}) == 1 for s in seeds)

    def vec(m, key):
        return [float(r[key]) for r in rows if r['mode'] == m]

    def total(m, key):
        return int(sum(vec(m, key)))

    def spread(m, key):
        xs = vec(m, key)
        return f'{int(sum(xs))} ({int(min(xs))}–{int(max(xs))})'

    def pair(m, what, among):
        return ratio(total(m, what), total(m, among))

    line('## ' + title)
    line()
    line(f'[{seeds[0]}–{seeds[-1]}]({name}.csv). Суммы, в скобках минимум–максимум на один мир.')
    line()
    table(['Режим', 'Опубликовано', 'Доступно', 'Лента открыта', 'Прочитано', 'Дали подписку'],
          [[m, *(spread(m, k) for k in ['posts','available_posts','opened_posts','read_posts','converting_posts'])]
           for m in 'ABC'])
    line('Выше один пост учитывается один раз независимо от числа читателей. Ниже единица наблюдения — один новый рекомендательный слот, не повторная выдача из подписок.')
    line()
    table(['Режим', 'Рекомендации / слоты', 'Открыто / рекомендовано', 'Прочитано / открыто', 'Подписки / чтения', 'Штатные подписки вне слота'],
          [[m, pair(m,'rec','slots'),pair(m,'rec_opened','rec'),pair(m,'rec_read','rec_opened'),
            pair(m,'follows','rec_read'),spread(m,'ordinary')] for m in 'ABC'])
    table(['Режим','Нулевых авторов','Доступны','Прочитаны','Получили подписку','Все подписки из постов'],
          [[m,spread(m,'cold'),*(pair(m,k,'cold') for k in ['cold_exposed','cold_read','cold_followed']),
            spread(m,'follows')] for m in 'ABC'])
    table(['Режим','≥7 дней · пары','На 100 жителей','≥7 / созревшие','≥30 дней · пары','≥30 / созревшие'],
          [[m,spread(m,'return7'), f"{total(m,'return7')/7.2:.2f}",pair(m,'return7','eligible7'),
            spread(m,'return30'), pair(m,'return30','eligible30')] for m in 'ABC'])
    a, c = vec('A','return7'), vec('C','return7')
    diff = [v-u for u,v in zip(a,c)]
    rng = random.Random(80)
    grouped = sorted(sum(rng.choices(diff,k=12))/7.2 for _ in range(50000))
    line(f"C−A: {sum(diff)/7.2:+.2f} пар на 100 жителей; 95% интервал по мирам "
         f"[{grouped[1250]:+.2f}; {grouped[48749]:+.2f}]. Побед/ничьих/поражений: "
         f"{sum(v>0 for v in diff)}/{sum(v==0 for v in diff)}/{sum(v<0 for v in diff)}. "
         "Разницы по порядку семян: " + ', '.join(f'{int(v):+}' for v in diff) + '.')
    line()
    table(['Режим','Верхние 10% / все чтения','Темы, среднее (мин–макс)','H, бит','Чтение, мин','Чтение + подписка, мин'],
          [[m,pair(m,'top_reads','reads'),
            f"{mean(vec(m,'topics')):.2f} ({int(min(vec(m,'topics')))}–{int(max(vec(m,'topics')))})",
            f"{mean(vec(m,'entropy')):.3f}",spread(m,'minutes'),total(m,'minutes')+2*total(m,'follows')]
           for m in 'ABC'])
    def change(m,k):
        return 100*(total(m,k)/total('OFF',k)-1)
    metrics = ['work_days','wages_minor','rest_min','meetings','hobby_min','ordinary']
    table(['Режим','Рабочие дни','Зарплата, мин. ед.','Сон, мин','Встречи','Досуг, мин','Обычные подписки'],
          [[m,*(str(total(m,k)) + (f' ({change(m,k):+.2f}%)' if m!='OFF' else '') for k in metrics)]
           for m in ['OFF','A','B','C']])
    minima = []
    for k in metrics:
        values = [(100*(c/a-1),s,int(a),int(c)) for a,c,s in zip(vec('OFF',k),vec('C',k),seeds) if a]
        val, seed, before, after = min(values)
        minima.append(f'{seed}: {before}→{after} ({val:+.1f}%)')
    line('Худшие изменения C к OFF в одном мире, в том же порядке: ' + '; '.join(minima) + '.')
    line()


line('# Результаты после ограничения по времени публикации')
line()
line('Киев-2019 — название стандартного набора с несколькими городами. 12 миров × 60 жителей × 90 суток в каждой серии. '
     'По каждому seed: OFF, A, повтор A, B, C. Запуск останавливается при несовпадении первых 61 строки между вариантами '
     'или журнала и локальных решений двух A. Всего 180 прогонов, 36 пар A/A. Выбор C был сделан до пересчёта.')
line()
for name, caption in [('prospective','Независимая проверка после исправления'),('main','Повтор основной серии'),
                      ('holdout','Повтор прежней отложенной серии')]:
    describe(name, caption)
line('## Время и память')
line()
bench = group('scale.csv')
table(['Жители','Режим','Секунды, медиана (мин–макс)','Пик RSS, МиБ · медиана (мин–макс)','События','Подписки из поста'],
      [[n,m,f'{median(t):.3f} ({min(t):.3f}–{max(t):.3f})',f'{median(mem):.1f} ({min(mem):.1f}–{max(mem):.1f})',
        data[0]['events'],data[0]['follows']]
       for n in [150,1000] for m in ['OFF','C']
       for data in [[r for r in bench if int(r['n'])==n and r['mode']==m]]
       for t in [[float(r['wall_s']) for r in data]] for mem in [[int(r['rss_kib'])/1024 for r in data]]])
line('Linux, seed 80401, 14 суток. Три повтора каждого режима, чередование порядка. '
     'Полное время CLI run с открытием и записью SQLite, без создания мира, отладочного наблюдателя и браузера. '
     'Пик RSS дочернего процесса из wait4, не память всей машины. [Сырые измерения](scale.csv). '
     'Эти цифры не экстраполируются на длинные сохранения или Windows.')
line()
line('## Что именно считали')
line()
line('* Доступность не равна открытию. Открытие не равно чтению. Количество подписок сверено с выполненными Follow, '
     'эффектами, временем, читателем, автором, публикацией и отдельными локальными наблюдениями; обычные подписки не приписаны постам.')
line('* Нулевой автор — счётчик равен нулю непосредственно до выхода поста. Считаем автора один раз внутри мира '
     'и засчитываем только охват и подписки из его записей, опубликованных при таком нуле.')
line('* Повтор — тот же читатель после подписки прочитал по подпискам другой пост этого автора, '
     'опубликованный уже после действия. Порог ≥7 или ≥30 × 1440 минут от времени подписки до начала следующего чтения. '
     'Это кумулятивный критерий до конца опыта, не строгое попадание в конкретный день. '
     'В знаменателе только подписки с достаточным окном. В числителе пары, не уникальные люди и не доказанная польза.')
line('* 95% интервал — процентильный парный bootstrap по 12 мирам, 50 000 повторов с seed 80. '
     'Миров мало, интервал описательный. H — энтропия Шеннона по темам прочитанных постов, затем среднее по мирам. '
     'Верхняя группа — ceil(10% всех писавших) по фактическим чтениям в каждом мире.')
line('* Рабочие дни — строки недельного ритма с работой, зарплата — сумма Payday, сон — '
     'успешный SpendTime.Sleep и отдельные life.session sleep. Встречи — успешные двусторонние Meet и состоявшиеся '
     'календарные встречи, не приглашения. Досуг — session book, series, walk, sport, games, party. '
     'Это наблюдаемые прокси, не исчерпывающий распорядок и не оценка благополучия.')
line('* В OFF нет регистратора выбора, а не нулевая доступность постов. Обычные подписки, расчётная аудитория, '
     'посещения экрана игроком и локальные чтения — разные явления.')
(folder/'RESULTS.md').write_text('\n'.join(lines)+'\n', encoding='utf8')
