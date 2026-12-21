"""Mutate copies of the published real holdouts, not their retained journals."""
import json
import pathlib
import tempfile
import unittest
from summarize import summarize

PACK = pathlib.Path(__file__).parent / 'evidence' / 'scale-150-500.json'

class Holdout(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(PACK.read_text())['results']
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def check(self):
        paths = []
        for name, value in self.raw.items():
            path = pathlib.Path(self.tmp.name) / (name + '.json')
            path.write_text(json.dumps(value))
            paths.append(path)
        return summarize(paths, [(180152,150), (180502,500)])

    def daily(self):
        return self.raw['daily-180152']['runs'].values()

    def rejects(self):
        with self.assertRaises(ValueError):
            self.check()

    def test_unmodified_published_pairs(self):
        rows = self.check()
        self.assertEqual(len(rows), 4)
        for row in rows:
            if row['mode'] == 'daily':
                self.assertEqual((row['off']['days'], row['on']['days']), (31,31))
            else:
                self.assertIn('stock', row)

    def test_missing_stock(self):
        del self.raw['month-180152']['runs']['stock']
        self.rejects()

    def test_one_day_with_original_final_hash(self):
        for r in self.daily():
            r['parts'][0]['days'] = r['parts'][0]['days'][:1]
            r['n_days'] = 1
        self.rejects()

    def test_repeated_day_number(self):
        for r in self.daily(): r['parts'][0]['days'][10]['day'] = 10
        self.rejects()

    def test_permuted_rows_same_p95(self):
        for r in self.daily():
            ds = r['parts'][0]['days']
            ds[1], ds[2] = ds[2], ds[1]
        self.rejects()

    def test_intermediate_clock_not_just_last(self):
        for r in self.daily(): r['parts'][0]['days'][15]['now'] -= 1
        self.rejects()

    def test_both_arms_shifted_together(self):
        for r in self.daily():
            part = r['parts'][0]
            part['open']['now'] += 1440
            for day in part['days']: day['now'] += 1440
            r['state']['now'] += 1440
        self.rejects()

    def test_matching_but_wrong_final_clock(self):
        for r in self.daily(): r['state']['now'] -= 1
        self.rejects()

    def test_monthly_clock_must_reach_month(self):
        for r in self.raw['month-180502']['runs'].values(): r['state']['now'] -= 1440
        self.rejects()

    def test_month_field_cannot_bypass_daily_chronology(self):
        for r in self.daily():
            r['month_wall_us'] = 1
            r['parts'][0]['days'] = []
            r['n_days'] = 0
        self.rejects()

    def test_cached_percentile_disagrees_with_samples(self):
        for r in self.daily(): r['p95_day_us'] += 1
        self.rejects()
