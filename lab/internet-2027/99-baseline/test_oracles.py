"""Offline unit/regression tests. Optional source checks read only pinned Git data."""
import json
import unittest

from audit import HERE, cases
from control import contract, example, same
from desktop import calendar, cash
from measure import check


class Local(unittest.TestCase):
    def reject(self, change, reason):
        d = example()
        change(d)
        with self.assertRaisesRegex(ValueError, '^' + reason + '$'):
            contract(d)

    def test_positive(self):
        contract(example())

    def test_one_field(self):
        self.reject(lambda d: d.update(world_id='other'), 'world_id')
        self.reject(lambda d: d['opens'][1].__setitem__(1, 439), 'time')
        self.reject(lambda d: d['balances'][1].__setitem__(2, 354), 'amount')
        self.reject(lambda d: d['post'].update(visibility='public'), 'visibility')

    def test_leaked_previews(self):
        for k in ['search', 'quote', 'notification', 'namesake', 'other_world', 'revoked', 'forwarded']:
            for field, value in [('preview', None), ('text', ''), ('count', 0), ('allowed', True)]:
                with self.subTest(view=k, field=field):
                    self.reject(lambda d: d['readers'][k].update({field: value}), 'access')

    def test_currency(self):
        self.assertEqual(cash(dict(cash_uah=-123.45)), -12345)
        with self.assertRaises(ValueError):
            cash(dict(cash_uah=1.005))
        self.reject(lambda d: d['balances'][2].__setitem__(0, -4690), 'retry')
        self.reject(lambda d: d['balances'][3].__setitem__(2, 355), 'refund')
        self.reject(lambda d: d['cancelled'].update(cost_minutes=1), 'cancel')

    def test_numbers_are_not_ids_or_booleans(self):
        self.reject(lambda d: d['app_ids'].__setitem__(0, True), 'accounts')
        self.reject(lambda d: d['balances'][1].__setitem__(0, 7655.0), 'amount')
        self.reject(lambda d: d['readers']['search'].update(allowed=0), 'access')
        with self.assertRaises(ValueError):
            same([1, 2], [1], 'length')

    def test_dedup_and_last_seat(self):
        self.reject(lambda d: d.update(known=7), 'dedup')
        self.reject(lambda d: d.update(last_seat=[2, 3]), 'capacity')

    def test_calendar(self):
        self.assertEqual(calendar(0), '2019-01-01 00:00')
        self.assertEqual(calendar(-1), '2018-12-31 23:59')
        self.assertEqual(calendar((365 + 59) * 1440), '2020-02-29 00:00')
        self.assertEqual(calendar(365 * 1440 - 1), '2019-12-31 23:59')
        with self.assertRaises(ValueError):
            calendar(False)

    def test_no_empty_success(self):
        with self.assertRaises(ValueError):
            check([], 99001)
        rows = [json.loads(x) for x in (HERE / 'evidence/main.jsonl').read_text().splitlines()[1:]]
        rows[1]['cases'].pop()
        with self.assertRaises(ValueError):
            check(rows, 99001)

    def test_archive(self):
        cases(HERE / 'evidence', 'main', 99001)

    def test_clean_archive(self):
        cases(HERE / 'evidence', 'clean', 99101)

    def test_silent_loss_after_reload(self):
        _, rows = cases(HERE / 'evidence', 'main', 99001)
        rows[2]['cases'][-1]['final']['hero_minor'] -= 1
        with self.assertRaisesRegex(ValueError, 'upgrade'):
            check(rows, 99001)


if __name__ == '__main__':
    unittest.main()
