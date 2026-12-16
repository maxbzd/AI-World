"""Plain-language payslips for the controlled case or one exported synthetic run."""
import argparse
import json
from pathlib import Path

from ledger import date, validate


def when(t):
    return date(t).strftime('%d.%m.%Y %H:%M')


def money(n):
    return f"{'-' if n < 0 else ''}{abs(n)//100},{abs(n)%100:02d} ₴"


def payer(firm):
    return 'Внешний источник' if firm is None else f'Фирма №{firm}'


def receipt(r):
    time = when(r['at'])
    print(f"  №{r['seq']} · {time} · {payer(r['payer'])} · на руки {money(r['net'])}")
    if r['parts'] is None:
        print(f"    Период не записан. Условия на момент выплаты: №{r['current_seq']}.")
    else:
        for p in r['parts']:
            title = {'pensioner':'пенсионер', 'student':'студент',
                     'employee':'сотрудник', 'cashier':'кассир'}.get(p['title'], p['title'])
            print(f"    №{p['seq']} · {title or 'без названия'}: с {when(p['start'])} "
                  f"до {when(p['end'])} (не включая), ставка {money(p['rate'])}/мес.")
        if r['current'] != r['payer']:
            print("    На дату перечисления источник дохода уже изменился.")
    print(f"    Кошелёк: {money(r['before'])} → {money(r['after'])}"
          + (f", в том числе дивиденды {money(r['div'])}" if r['div'] else ''))


def history(rows):
    for r in rows:
        receipt(r)
    if rows:
        print('  Всего без дивидендов:', money(sum(r['net'] for r in rows)))
    else:
        print('  В журнале нет строки выплаты. Это не доказательство долга.')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('person',type=int,nargs='?',default=14)
    p.add_argument('--export',type=Path,help='synthetic JSON exported by --export')
    p.add_argument('--month',default=None,help='payment month, YYYY-MM')
    a = p.parse_args()
    if a.export:
        result = json.loads(a.export.read_text(encoding='utf-8'))
        tr = result['trace']
        mode = 'B' if any(r['tag'] for r in tr['posts']) else 'A'
        rows = validate(tr,mode)['payments']
        print(f"Мир {tr['seed']} · житель №{a.person} · вариант {mode}")
        history([r for r in rows if r['id']==a.person and
                 (a.month is None or date(r['at']).strftime('%Y-%m')==a.month)])
        return
    if a.person not in (14,15,16,20,22,23,24) or a.month not in (None, '2019-02'):
        p.error('Выберите №14, 15, 16, 20, 22, 23, 24 за февраль или передайте --export.')
    data = json.loads(Path(__file__).with_name('results.json').read_text(encoding='utf-8'))
    print('Учебный пример · февраль 2019. Варианты не складываются.')
    for mode, label in [('A','Расчёт №44'),('B','По времени действия ставки в январе')]:
        print(f'Житель №{a.person} · {label}')
        history([r for r in data['controls'][mode]['focus'] if r['id']==a.person])
    print('Учитывается срок назначения, не фактический выход на смену.')


if __name__ == '__main__':
    main()
