# aiworld-analysis

Набор для анализа экспериментов AI World. Читает файл мира (SQLite: `meta`, `events`, `llm_calls`) и **не лезёт в ядро**: журнал событий это истина, деньги, настроение и работа жителей восстанавливаются свёрткой событий (как в `core/src/world.rs`, но на Python).

## Установка

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e "analysis[test]"      # pandas, numpy, matplotlib, duckdb, pytest
```

Без установки: `PYTHONPATH=analysis python -m aiworld_analysis ...`.

## Что получить из ядра

```bash
cargo build --release -p aiworld-core            # бинарь target/release/aiworld
aiworld new --db w/base.db --seed 1 --residents 60
aiworld run --db w/base.db --months 6
for k in 1 2 3 4 5; do
  aiworld fork --db w/base.db --out w/f$k.db --reseed 1$k && aiworld run --db w/f$k.db --months 12
done
```

## CLI

```bash
python -m aiworld_analysis summary w/f1.db [--pack data/world/kyiv-2019]
python -m aiworld_analysis compare w/f1.db w/f2.db [--at 2020-01-01]
python -m aiworld_analysis plots   w/f1.db out/            # wealth.png, mood.png, event_mix.png, purchases.png
python -m aiworld_analysis forks   w/                      # каталог с *.db или список файлов
```

- `summary`: события по видам, деньги живых (p10/медиана/p90), Джини, доля в долгах, кризисы, смерти, покупки, социальный граф, вызовы моделей, **происхождение чисел (provenance)** и предупреждение, если заглушки преобладают.
- `compare` / `forks`: первое событие, где миры разошлись (метки `reseeded` не считаются); «тот же человек, другая судьба» (деньги, работа, настроение, жив/мёртв на общую дату или `--at`); для >= 3 форков ещё разложение дисперсии «удача против характера».

## Python API

```python
from aiworld_analysis import load_world, metrics, compare

w = load_world("w/f1.db")
w.events          # seq, t, date, kind, subject, payload + плоские скалярные поля
w.residents       # из born: черты, стартовые условия + итог (alive, died_t, cash_final_minor, ...)
w.actions         # одна строка на примитив: kind, ok, note, price_minor, provenance, cash_delta_minor, ...
w.wealth          # деньги жителя после каждого изменения (seq, t, id, cash_minor)
w.body            # health/energy/fitness/appearance/mood/skill после каждого изменения
w.fold.relations  # дельты отношений; w.fold.cashflow; w.fold.jobs; w.fold.moves
w.snapshot("2019-12-31")   # состояние всех жителей на дату

metrics.wealth_percentiles(w)       # p10..p90, mean, gini, share_in_debt по месяцам
metrics.purchases_by_category(w); metrics.social_edges(w); metrics.llm_stats(w)

ws = compare.collect_worlds(["w/f1.db", "w/f2.db", "w/f3.db"])
compare.first_divergence(ws[0], ws[1]); compare.fate_differences(ws); compare.luck_vs_character(ws)
```

Время `t` это минуты с 2019-01-01 00:00; `loader.sim_time_to_ts` переводит в `Timestamp`.

## Удача против характера

Для жителя *i* в форке *k* исход `y_ik` (деньги, настроение, здоровье, зарплата, жив). Форки делят прошлое и характер, различается только удача (зерно). Дисперсия раскладывается так:

- `luck_share`: внутрижителевая дисперсия между форками / полная;
- `persistent_share = 1 - luck_share`: устойчивые различия между людьми (с поправкой на шум конечного числа K форков);
- `traits_share`: часть полной дисперсии, объяснённая чертами Big Five (OLS по средним жителя, скорректированный R²);
- `traits_start_share`: то же с добавлением стартовых условий (деньги, зарплата, навык, пол).

Это грубая оценка: при K < 5 и 60 жителях она шумная, а `persistent_share` включает всё, что не удача (стартовые условия, район, профессия).

## Происхождение чисел

Все цены и зарплаты текущего пака это **заглушки** (`provenance = placeholder`). Сводка считает долю заглушек по числу записей и по сумме денег и печатает `ВНИМАНИЕ`, если они преобладают (>50%). Выводы про долги, Джини и богатство при этом говорят о движке, а не о реальности. Происхождение зарплат берётся из TOML пака (в журнале у `Born` его нет): пак ищется в `data/world/<имя>` от текущего каталога или корня репозитория, либо задаётся `--pack`.

## Тесты

```bash
cd analysis && pytest -q     # соберёт ядро в временный каталог; или AIWORLD_BIN=/путь/к/aiworld
```

Тесты на руками собранном мире проверяют свёртку (деньги, зажим настроения 0..100, смерть, переводы, отношения), на настоящем мире из ядра сверяют свёртку с `aiworld report` (живые, медиана, долги), проверяют форки, графики и CLI.

## Пример вывода

Мир `new --seed 1 --residents 60`, `run --months 6`, `fork --reseed 11`, `run --months 12`; `summary`:

```
Мир: f1.db   2019-01-01 -> 2020-07-01   событий: 17708
Создан: зерно 1, жителей 60, пак kyiv-2019
Пересев зерна (форк): seq 6030 -> зерно 11
Жителей: 60, живых: 58, умерших: 2

События по видам:
  action_resolved 9542
  reflected       4771
  living_costs    1053
  effects         1053
  payday          1039
  distress        186
  born            60
  died            2
  world_created   1
  reseeded        1

Деньги живых (грн): p10 -14,955  медиана 35,760  p90 216,990  среднее 93,322
Джини: 0.866   доля в долгах: 22.4%   настроение (среднее): 80.6
Финансовых кризисов: 186 (жителей затронуто: 43)
Смерти: #22 Halyna Tkachenko (70 л., natural causes); #37 Yulia Savchuk (82 л., natural causes)

Покупки по категориям (топ-8 по сумме):
  car_used                      10 шт.     1,624,145 грн
  smartphone                    80 шт.     1,147,979 грн
  gym_membership_month         630 шт.       600,008 грн
  haircut                      584 шт.       184,731 грн
  plastic_surgery_rhinoplasty     1 шт.        43,868 грн

Действий: 12175, выполнено 99.3%; по видам: spend_time 8577, say 1977, buy 1354, transfer 267

Социальный граф: связей 338, пар с контактом 169, средний вес 0.433, отрицательных 20

Вызовы моделей (kind, model: число, ср. запрос/ответ в символах, сбои разбора):
  decompose mock-v1       9542      1275 / 81     сбоев 0
  reflect   mock-v1       4771      1259 / 140    сбоев 0
  social    mock-v1       1977      1313 / 18     сбоев 0

Происхождение чисел (provenance):
  action_price  derived             3 записей         184,437 грн
  action_price  placeholder      1351 записей       4,241,451 грн
  living_costs  placeholder      1053 записей      11,660,483 грн
  пак kyiv-2019: цены {'placeholder': 247, 'derived': 1}, зарплаты {'placeholder': 41}
  ВНИМАНИЕ: заглушки (placeholder) преобладают: 99% суммы и 100% записей с ценой; все зарплаты пака тоже заглушки.
  Выводы про деньги (долги, Джини, богатство) НЕ говорят о реальности, только о движке.
```

Шесть форков одного мира (`forks`, фрагмент, реальный прогон):

```
Сравнение 6 миров на дату 2020-07-01: f1, f2, f3, f4, f5, f6

Где разошлись истории (первое отличающееся событие, метки reseeded не считаются):
  пар миров: 15, разошлись 15; первое расхождение: seq 6032 (2019-07-01), последнее: seq 6032 (2019-07-01); общих событий от 6030

Судьбы одних и тех же жителей (60): разница денег между мирами медиана 71,544 грн, макс 443,247 грн; разное настроение медиана 0.8
  с разной работой: 23; с разным исходом жив/мёртв: 3

Самые разные судьбы (топ-8 по разбросу денег):
  #43 Maria Rudenko: деньги 3,400 .. 446,647 грн, настроение ±14.6, работа: builder | marketer | software_developer
  #38 Viktoria Melnyk: деньги 156,586 .. 574,480 грн, настроение ±0.5, работа: entrepreneur
  #56 Daria Kovalchuk: деньги -170,068 .. 145,686 грн, настроение ±90.3, работа: dentist | entrepreneur | software_developer
  #1 Taras Kovalchuk: деньги 124,253 .. 411,431 грн, настроение ±0.5, работа: entrepreneur | it_support
  #52 Svitlana Polishchuk: деньги 3,332 .. 287,851 грн, настроение ±2.7, работа: engineer | entrepreneur | lawyer | office_worker | software_developer
  #29 Yurii Moroz: деньги 49,428 .. 322,530 грн, настроение ±0.5, работа: manager
  #39 Andrii Shevchenko: деньги 776,454 .. 1,048,106 грн, настроение ±0.8, работа: software_developer
  #21 Maksym Savchenko: деньги 153,974 .. 424,940 грн, настроение ±0.8, работа: engineer

Удача против характера (доли дисперсии исхода между жителями x мирами на эту дату):
          K_forks  n_residents     total_var  luck_share  persistent_share  traits_share  traits_start_share strongest_trait
outcome                                                                                                                     
cash_uah        6           60  2.624619e+10       0.144             0.856         0.000               0.000        openness
mood            6           60  9.154470e+02       0.143             0.857         0.032               0.000    extraversion
health          6           60  7.871500e+01       0.018             0.982         0.000               0.145   agreeableness
wage_uah        6           60  5.648085e+08       0.301             0.699         0.000               0.000    extraversion
alive           6           60  2.500000e-02       0.338             0.662         0.000               0.000        openness
```
