"""Rebuild aggregate tables solely from the published matched trials."""
from collections import Counter
import csv
from pathlib import Path

ROOT=Path(__file__).resolve().parent/"evidence"
LABEL={"economy":"A","fit":"B","steady":"C","incumbent":"один","free":"бесплатный","paid":"подписка"}
def read(name,first,n,policies):
    with (ROOT/f"{name}.csv").open() as file:
        rows=list(csv.DictReader(file))
    assert len(rows)==n*6
    result={}
    for p in policies:
        for k in ("incumbent","free","paid"):
            subset=[r for r in rows if r["policy"]==p and r["scenario"]==k]
            assert [int(r["seed"]) for r in subset]==list(range(first,first+n))
            result[p,k]=subset
    for seed in range(first,first+n):
        group=[r for r in rows if int(r["seed"])==seed]
        assert len({r["roster"] for r in group})==1
        assert all(int(r["legacy_minor"])==0 and int(r["no_use"])+int(r["users"])==32 for r in group)
    return result


def agg(rows):
    z=Counter()
    for r in rows:
        z.update({k:int(v) for k,v in r.items() if k not in
                  {"seed","policy","scenario","resident_digest","journal_sha256","roster"}})
    z["again"]=z["installs"]-z["trial_pairs"]
    assert z["payments_minor"]==2103*(z["subscriptions"]+z["renewals"])
    return z


def table(title,rows):
    print("##",title,"\n")
    print("За всю серию, кроме активных за последние 7 дней. Сценарий «один»: только существующий сервис.\n")
    print("| Правило | Второй продукт | Использовали хотя бы один / ни одного | Уникальных проб / повторных установок | Регистрации / отказы | Два в одном окне | Переходы | Удаления | Активны 7 дней, старый / новый | Новый: все / вернулись ≥30 дней |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for (p,k),group in rows.items():
        s=agg(group)
        print(f"| {LABEL[p]} | {LABEL[k]} | {s['users']} / {s['no_use']} | {s['trial_pairs']} / {s['again']} | {s['registrations']} / {s['declines']} | {s['multi_same_window']} | {s['migrated']} | {s['uninstalls']} | {s['old_active']} / {s['new_active']} | {s['new_total']} / {s['new_returned_30']} |")
    print("\n| Правило | Второй продукт | Срок совпал / расчёты | На 100 мин | Минут | Подписки / продления / отмены | Покупки, коп. | Поддержка, коп. / отказов | Встречи с изменением связи / публикации | Записей магазина |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for (p,k),group in rows.items():
        s=agg(group)
        print(f"| {LABEL[p]} | {LABEL[k]} | {s['horizon_matches']} / {s['visits']} ({100*s['horizon_matches']/s['visits']:.1f}%) | {100*s['horizon_matches']/s['minutes']:.2f} | {s['minutes']} | {s['subscriptions']} / {s['renewals']} / {s['cancellations']} | {s['payments_minor']} | {s['support_minor']} / {s['support_failed']} | {s['meet_relation']} / {s['posts']} | {s['checked']} |")
    print()


def gates(groups):
    print("## Дополнительное правило, пороги из FOLLOWUP.md\n")
    print("| Новичок | Повторы B → C | Совпадения B → C | Платежи, коп. B → C | Установлены / активны за 30 суток B → C | Прошёл |")
    print("|---|---:|---:|---:|---:|---|")
    for scenario in ("free","paid"):
        b,c=[agg(groups[p,scenario]) for p in ("fit","steady")]
        passed=(4*c["again"]<=3*b["again"] and 100*c["horizon_matches"]>=95*b["horizon_matches"]
                and 100*c["payments_minor"]<=105*b["payments_minor"])
        print(f"| {LABEL[scenario]} | {b['again']} → {c['again']} | {b['horizon_matches']} → {c['horizon_matches']} | {b['payments_minor']} → {c['payments_minor']} | {b['installed']} / {b['active_30d']} → {c['installed']} / {c['active_30d']} | {'Да' if passed else 'Нет'} |")


if __name__=="__main__":
    print("# Сверка №86\n")
    print("A — экономия, B — потребность и круг знакомых, C — то же с более долгим хранением. Один человек может работать в двух сервисах. Проба — уникальная пара «житель × приложение», расчёт — принятие команды Visit. Все суммы в сотых гривны.\n")
    initial=read("paired",86101,16,("economy","fit"))
    independent=read("independent",86201,4,("economy","fit"))
    extra=read("followup",86301,16,("fit","steady"))
    table("Основные 16 миров",initial)
    table("Ещё 4 мира из чистой копии",independent)
    table("Проверка удержания на новых 16 мирах",extra)
    gates(extra)
