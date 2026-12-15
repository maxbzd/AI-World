"""Independent integer fixtures; the scheduler and saved replay are tested by run.py."""
import unittest
from datetime import date

from periods import DAY, START, check_book, months, projections, segments, stable_dates, cash_gaps


def term(seq, tick, base=3100, payer=1, **kw):
    return dict(person=kw.pop('person', 2), alive=kw.pop('alive', True), seq=seq,
                tick=tick, payer=payer, base=base,
                schedule=kw.pop('schedule', 'full_time'), **kw)


def fixture(*changes, start=START, days=40):
    prices = {str(tick + offset): 1 for _, _, tick in months(days, start)
              for offset in (0, 4 * DAY + 480)}
    return dict(days=days, prices=prices, net_ratio=1, changes=changes,
                minutes=[(*((480, 240) if (start.weekday() + day) % 7 < 5 else (0, 0)),
                          660 if day % 4 < 2 else 0, 0) for day in range(days)], firms=[], wages=[])


def amounts(*changes):
    return [x['B'] for x in projections(fixture(*changes)).values()]


class TestPeriods(unittest.TestCase):
    def test_entry_and_exit(self):
        for day in (1, 4, 5, 31):
            for minute in (0, 479, 480, 1439):
                tick = DAY * (day - 1) + minute
                with self.subTest(day=day, minute=minute):
                    before = term(1, 0, 31 * DAY)
                    self.assertEqual(amounts(term(2, tick, 31 * DAY)), [31 * DAY - tick])
                    self.assertEqual(amounts(before, term(2, tick, 0)), [tick] if tick else [])

    def test_cash_gap_not_a_claim_for_debt(self):
        old = term(1, 0, payer=None, title='translator')
        new = term(8, 44640, payer=3, title='employee')
        trace = fixture(old, new)
        trace['firms'] = [dict(seq=7, tick=44640, payer=3)]
        gap, = cash_gaps(trace)
        self.assertEqual((gap['statement'], gap['seq']), (7, 8))
        trace['wages'] = [dict(person=2, tick=50880)]
        self.assertEqual(cash_gaps(trace), [])
        self.assertEqual(cash_gaps(fixture(old, term(2, DAY, 0), new)), [])
        self.assertEqual(cash_gaps(fixture(old, term(2, DAY, alive=False), new)), [])

    def test_one_rate_does_not_reprice_prior_days(self):
        self.assertEqual(amounts(term(1, 0), term(2, 20 * DAY, 6200)), [4200])

    def test_vendor_change_is_not_a_duplicate(self):
        old = term(1, 0)
        new = term(2, 4 * DAY, 6200, None)
        rows = list(projections(fixture(old, new)).values())
        self.assertEqual(sorted((r['tick'], r['B']) for r in rows),
                         [(44640, 400), (50880, 5400)])

    def test_two_partial_positions_at_same_payer(self):
        roles = [term(1, 0, 1200, slot='am', schedule='part_time'),
                 term(2, 0, 930, slot='pm', schedule='part_time'),
                 term(3, 10 * DAY, 0, slot='pm', schedule='part_time')]
        self.assertEqual(sorted(amounts(*roles)), [300, 1200])

    def test_location_is_not_a_timesheet(self):
        old = term(1, 0, city='kyiv', firm_city='warsaw', remote=True)
        moved = term(2, DAY, city='lisbon', firm_city='warsaw', remote=True)
        self.assertEqual(amounts(old, moved), [3100])
        self.assertEqual(amounts(old, term(2, DAY, 0, city='lisbon')), [100])

    def test_zero_schedule_unknown_not_no_income(self):
        row, = projections(fixture(term(1, 0, schedule='freelance'))).values()
        self.assertEqual(row['B'], 3100)
        self.assertIsNone(row['C'])

    def test_switching_shift_calendar_is_ambiguous(self):
        for schedule in ['full_time', 'part_time', 'shifts']:
            row, = projections(fixture(term(1, 0), term(2, 16 * DAY, schedule=schedule))).values()
            self.assertEqual(row['B'], 3100)
            self.assertEqual(row['C'], None if schedule == 'shifts' else 3100)

    def test_partial_shift_on_weekend(self):
        # Two days on, two off, so Saturday Jan 5 is a shift. January has 16 shifts.
        row, = projections(fixture(term(1, 4 * DAY + 720, 3200, schedule='shifts'),
                                   term(2, 5 * DAY, 0))).values()
        self.assertEqual(row['C'], 100)

    def test_weekend_is_not_two_shifts(self):
        # Saturday/Sunday 5 and 6 January 2019.
        row, = projections(fixture(term(1, 4 * DAY), term(2, 6 * DAY, 0))).values()
        self.assertEqual((row['B'], row['C']), (200, 0))

    def test_no_double_rounding_or_payment_for_zero_length(self):
        self.assertEqual(amounts(term(1, 0, 1), term(2, 10 * DAY, 1),
                                 term(3, 20 * DAY, 1)), [1])
        self.assertEqual(amounts(term(1, 0, 6200), term(2, 0, 3100)), [3100])

    def test_first_payment_cannot_invent_old_period(self):
        self.assertFalse(projections(fixture(term(1, 0), days=35)))
        self.assertFalse(projections(fixture(term(1, 31 * DAY))))
        with self.assertRaises(ValueError):
            list(months(180, date(2019, 1, 10)))

    def test_leap_day_and_year_end(self):
        for year, month, days in [(2019, 2, 28), (2020, 2, 29), (2019, 12, 31)]:
            start = date(year, month, 1)
            trace = fixture(term(1, DAY * (days - 1), 100 * days), start=start)
            row, = projections(trace, start).values()
            self.assertEqual((row['B'], row['tick']), (100, DAY * days))

    def test_death_ends_exposure(self):
        self.assertEqual(amounts(term(1, 0), term(2, 3 * DAY, alive=False)), [300])

    def test_repeated_revision_and_reversal(self):
        for second in [term(1, 0), term(2, DAY - 1)]:
            with self.assertRaises(ValueError):
                list(segments(fixture(term(1, DAY), second)))

    def test_invalid_inputs(self):
        for first in (term(1, -2), term(1, 0, -1), term(1, 0, schedule='vacant')):
            with self.assertRaises(ValueError):
                amounts(first)
        trace = fixture(term(1, 0))
        trace['prices']['44640'] = 0
        with self.assertRaises(ValueError):
            projections(trace)

    def test_missing_statement_is_not_a_reconstructed_payment(self):
        trace = fixture(term(1, 0), term(2, 10 * DAY, 0))
        row, = projections(trace).values()
        self.assertEqual(row['B'], 1000)
        self.assertIsNone(row['firm_seq'])
        self.assertEqual(trace['wages'], [])


def statement():
    # One worker also receives a dividend. Sales posted earlier must not be credited twice.
    trace = fixture(term(2, 0))
    trace['firms'] = [dict(seq=4, tick=44640, payer=1, before=100, after=-2925,
                           revenue=500, costs=3300, profit=-2800, dividends=25,
                           sales_already_credited=200, rounding=0)]
    trace['wages'] = [dict(seq=4, tick=44640, payer=1, person=2, source='business_monthly',
                           firm_seq=1, basis_seq=2, base=3100, net=3100, before=40,
                           dividends=25, after=3165, period=None)]
    return trace


class TestReconciliation(unittest.TestCase):
    def test_insufficient_cash_no_invented_cut(self):
        trace = statement()
        self.assertLess(trace['firms'][0]['after'], 0)
        self.assertEqual(list(check_book(trace).values()), [3100])

    def test_missing_entire_payment(self):
        trace = statement()
        self.assertEqual(stable_dates(trace, check_book(trace)), 1)
        for payer in (None, 1):
            trace['changes'][0]['payer'] = payer
            with self.assertRaisesRegex(ValueError, 'missing receipt'):
                stable_dates(trace, {})

    def test_same_tick_requires_sequence(self):
        trace = statement()
        trace['changes'][0]['tick'] = 44640
        self.assertEqual(stable_dates(trace, {}), 0)

    def test_one_kopeck_matters(self):
        for section, fields in (('firms', ('after', 'costs', 'sales_already_credited')),
                                ('wages', ('after', 'net', 'base', 'dividends'))):
            for name in fields:
                trace = statement()
                trace[section][0][name] += 1
                with self.subTest(name=name), self.assertRaises(ValueError):
                    check_book(trace)

    def test_balanced_wallet_wrong_net(self):
        trace = statement()
        trace['wages'][0]['net'] += 1
        trace['wages'][0]['after'] += 1
        with self.assertRaisesRegex(ValueError, 'net'):
            check_book(trace)

    def test_period_fabrication_and_duplicate(self):
        trace = statement()
        trace['wages'][0]['period'] = '2019-01'
        with self.assertRaisesRegex(ValueError, 'period'):
            check_book(trace)
        trace = statement()
        trace['wages'] *= 2
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            check_book(trace)


if __name__ == '__main__':
    unittest.main()
