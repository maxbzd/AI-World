"""Standalone reader regressions over the recorded controlled and held-out histories."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import unittest

from story import history, money

HERE = Path(__file__).resolve().parent


def render(rows, firms=None):
    stream = StringIO()
    with redirect_stdout(stream):
        history(rows, firms)
    return stream.getvalue()


def fixture(person, mode):
    controls = json.loads((HERE / 'results.json').read_text(encoding='utf-8'))['controls']
    return [r for r in controls[mode]['focus'] if r['id'] == person]


class Story(unittest.TestCase):
    def test_no_retroactive_period(self):
        view = render(fixture(14, 'A'))
        self.assertIn('Период не записан', view)
        self.assertNotIn('не включая', view)
        self.assertIn('16 156,06 ₴', view)

    def test_current_employer_not_used_as_source(self):
        view = render(fixture(24, 'B'))
        self.assertIn('Внешний источник', view)
        self.assertIn('источник дохода уже изменился', view)
        self.assertIn('9 698,34 ₴', view)
        self.assertNotIn('Фирма №501', view)

    def test_gap_is_not_a_debt_or_zero_payment(self):
        self.assertIn('не доказательство долга', render(fixture(24, 'A')))
        self.assertIn('на руки 0,00 ₴', render(fixture(23, 'A')))

    def test_pair_from_held_out_world(self):
        rows = json.loads((HERE / 'owner.json').read_text(encoding='utf-8'))['rows']
        pair = next(w for w in rows if w['seed'] == 71202)['first_exclusion']
        view = render([pair['first'], pair['later']], {'1': {'name': 'Мастерская'}})
        self.assertIn('Фирма №1 «Мастерская»', view)
        self.assertIn('Фирма №3', view)
        self.assertEqual(view.count('12.03.2019 12:21'), 2)
        self.assertIn('Всего без дивидендов: 12 044,82 ₴', view)
        self.assertIn('-51 903,12 ₴', view)

    def test_translate_pack_labels_only(self):
        row = fixture(24, 'B')[0]
        for key, title in [('waiter', 'Официант'), ('shop_assistant', 'Продавец'),
                           ('taxi_driver', 'Таксист'), ('Фотограф в кафе', 'Фотограф в кафе')]:
            row['parts'][0]['title'] = key
            self.assertIn(f' · {title}:', render([row]))

    def test_signed_minor_units(self):
        self.assertEqual(money(-1), '-0,01 ₴')
        self.assertEqual(money(123456789), '1 234 567,89 ₴')


if __name__ == '__main__':
    unittest.main()
