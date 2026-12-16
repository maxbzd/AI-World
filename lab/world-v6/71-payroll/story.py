"""Plain-language payslips for the controlled case or one exported synthetic run."""
import argparse
import json
from pathlib import Path

from ledger import date, validate


# Labels from core/src/vocation.rs at #40, for this standalone reader.
# Preserve every other title exactly as recorded, including custom professions.
TITLES = {
    'software_developer': 'Разработчик ПО',
    'it_support': 'ИТ-поддержка',
    'engineer': 'Инженер',
    'teacher': 'Учитель',
    'university_lecturer': 'Преподаватель вуза',
    'kindergarten_worker': 'Воспитатель',
    'nurse': 'Медсестра',
    'doctor': 'Врач',
    'dentist': 'Стоматолог',
    'pharmacist': 'Фармацевт',
    'driver': 'Водитель',
    'taxi_driver': 'Таксист',
    'courier': 'Курьер',
    'shop_assistant': 'Продавец',
    'cashier': 'Кассир',
    'waiter': 'Официант',
    'cook': 'Повар',
    'office_worker': 'Офисный работник',
    'accountant': 'Бухгалтер',
    'manager': 'Менеджер',
    'sales_manager': 'Менеджер по продажам',
    'marketer': 'Маркетолог',
    'lawyer': 'Юрист',
    'bank_clerk': 'Банковский служащий',
    'civil_servant': 'Госслужащий',
    'police_officer': 'Полицейский',
    'military': 'Военный',
    'builder': 'Строитель',
    'repairman': 'Мастер по ремонту',
    'factory_worker': 'Рабочий на заводе',
    'security_guard': 'Охранник',
    'cleaner': 'Уборщик',
    'hairdresser_beauty': 'Парикмахер',
    'artist_designer': 'Дизайнер',
    'journalist': 'Журналист',
    'entrepreneur': 'Предприниматель',
    'freelancer': 'Фрилансер',
    'farmer_agri': 'Фермер',
    'student': 'Студент',
    'unemployed': 'Безработный',
    'pensioner': 'Пенсионер',
    'employee': 'Сотрудник',
}


def when(t):
    return date(t).strftime('%d.%m.%Y %H:%M')


def money(n):
    return f"{'-' if n < 0 else ''}{abs(n)//100:_},{abs(n)%100:02d} ₴".replace('_', ' ')


def payer(firm, companies):
    if firm is None:
        return 'Внешний источник'
    name = companies.get(str(firm), {}).get('name')
    return f'Фирма №{firm}' + (f' «{name}»' if name else '')


def receipt(r, companies):
    time = when(r['at'])
    print(f"  №{r['seq']} · {time} · {payer(r['payer'], companies)} · на руки {money(r['net'])}")
    if r['parts'] is None:
        print(f"    Период не записан. Условия на момент выплаты: №{r['current_seq']}.")
    else:
        for p in r['parts']:
            title = TITLES.get(p['title'], p['title'])
            print(f"    №{p['seq']} · {title or 'без названия'}: с {when(p['start'])} "
                  f"до {when(p['end'])} (не включая), ставка {money(p['rate'])}/мес.")
        if r['current'] != r['payer']:
            print("    На дату перечисления источник дохода уже изменился.")
    print(f"    Кошелёк: {money(r['before'])} → {money(r['after'])}"
          + (f", в том числе дивиденды {money(r['div'])}" if r['div'] else ''))


def history(rows, companies=None):
    for r in rows:
        receipt(r, companies or {})
    if rows:
        print('  Всего без дивидендов:', money(sum(r['net'] for r in rows)))
    else:
        print('  В журнале нет строки выплаты. Это не доказательство долга.')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('person', type=int, nargs='?', default=14)
    p.add_argument('--export', type=Path, help='полная выгрузка мира из run.py --export')
    p.add_argument('--month', help='месяц выплаты в формате ГГГГ-ММ')
    a = p.parse_args()
    if a.export:
        result = json.loads(a.export.read_text(encoding='utf-8'))
        tr = result['trace']
        mode = 'B' if any(r['tag'] for r in tr['posts']) else 'A'
        rows = validate(tr, mode)['payments']
        print(f"Мир {tr['seed']} · житель №{a.person} · вариант {mode}")
        history([r for r in rows if r['id'] == a.person and
                 (a.month is None or date(r['at']).strftime('%Y-%m') == a.month)], tr['companies'])
        return
    if a.person not in (14, 15, 16, 20, 22, 23, 24) or a.month not in (None, '2019-02'):
        p.error('Выберите №14, 15, 16, 20, 22, 23, 24 за февраль или передайте --export.')
    data = json.loads(Path(__file__).with_name('results.json').read_text(encoding='utf-8'))
    print('Учебный пример · февраль 2019. Варианты не складываются.')
    for mode, label in [('A', 'Расчёт №44'), ('B', 'По времени действия ставки в январе')]:
        print(f'Житель №{a.person} · {label}')
        history([r for r in data['controls'][mode]['focus'] if r['id'] == a.person])
    print('Учитывается срок назначения, не фактический выход на смену.')


if __name__ == '__main__':
    main()
