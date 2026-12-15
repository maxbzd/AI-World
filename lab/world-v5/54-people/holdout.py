"""Unseen offline world and occupations. Kept separate from tuning cases."""
from collections import Counter
import sys

from bench import measure
from desktop import desktop, viewer, world


def check(browser, base, sample, old):
    p, errors, dossiers = viewer(browser, base, 1440, old)
    first, rendered = [], []
    for resident in sample:
        measure(p, resident["name"])
        names = [s.removeprefix("★ ") for s in p.locator(".name-cell div b").all_inner_texts()]
        first.append(bool(names) and names[0] == resident["name"])
        rendered.append(resident["name"] in names)
        if not old:
            assert int(p.locator("[data-pp-id]").first.get_attribute("data-pp-id")) == resident["id"]
    assert not dossiers and not errors
    print("old" if old else "new", "first / rendered / tested", sum(first), sum(rendered), len(first))
    if not old:
        assert all(first)
        cases = [
            ("Гравёр по стеклу", "гравёра"),
            ("Плетельщица корзин", "плетельщицей корзин"),
            ("Оператор телескопа", "оператору телескопа"),
            ("Оптик-конструктор", "оптика конструктора"),
            ("Актёр дубляжа", "актером дубляжа"),
            ("Водитель автобуса", "водителями автобуса"),
            ("Ювелир", "ювелиры"),
            ("Психолог", "психологов"),
            ("Эксперт по редким книгам", "эксперта редких книг"),
            ("Смотритель маяка", "смотрителей маяков"),
            ("Редактор подкастов", "редактору подкастов"),
            ("Розробниця ігор", "розробниці ігор"),
            ("Кравець", "кравця"),
            ("Режиссёр", "режиссеру"),
            ("C# разработчик", "C# разработчика"),
            ("Механик 2 категории", "механиком 2 категории"),
            ("Обувной мастер", "обувного мастера"),
            ("Ловец снов", "ловца снов"),
        ]
        fresh = [
            ("Почтальон", "почтальону"),
            ("Реставратор мебели", "реставратором мебели"),
            ("Часовщик", "часовщика"),
            ("Плавец", "пловца"),
            ("Певец", "певцом"),
            ("Диктор новостей", "диктора новостей"),
            ("Лікар", "лікаря"),
            ("Воротар", "воротарем"),
            ("Художник-постановщик", "художника постановщика"),
            ("Модельер", "модельеров"),
            ("Игровой дизайнер", "игрового дизайнера"),
            ("Звукорежиссёр", "звукорежиссера"),
            ("Купец", "купцу"),
            ("Агент внешних связей", "агентом внешних связей"),
            ("Бібліотекар", "бібліотекарем"),
            ("Радиоведущий", "радиоведущего"),
        ]
        for label, examples in [("review", cases), ("fresh", fresh)]:
            fixture(p, label, examples)
    p.close()


def fixture(p, label, cases):
    counts = p.evaluate("""async cases => {
          const {search,rowsOf}=await import('/app/pages/people-search.js');
          const people=rowsOf({residents:cases.map(([profession],i)=>({
            id:2000+i, name:"Незнакомец", age:35, city:"kyiv", profession
          }))});
          return [false,true].map(mode=>cases.filter(([,q],i)=>
            search(people,q,mode)[0]?.id!==i+2000).map(([,q])=>q));
        }""", cases)
    for mode, misses in zip(["lexical", "forms"], counts):
        print("fixture", label, mode, len(cases)-len(misses), "/", len(cases), "misses", misses)
    if label == "review":
        assert not counts[-1], counts[-1]


if __name__ == "__main__":
    with desktop(sys.argv[1]) as (browser, base, call):
        pool = world(call, 1000, 54991)["residents"]
        count = Counter(r["name"] for r in pool)
        unique = sorted((r for r in pool if count[r["name"]] == 1), key=lambda r:r["net_worth_uah"])
        print("1000 residents,", len(unique), "unique names")
        sample = [unique[i * (len(unique) - 1) // 49] for i in range(50)]
        assert len({r["id"] for r in sample}) == 50
        for old in (True, False):
            check(browser, base, sample, old)
