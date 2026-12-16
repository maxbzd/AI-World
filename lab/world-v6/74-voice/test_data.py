import copy
import unittest
from verify import load_cases, summary, verify


class Data(unittest.TestCase):
    def setUp(self):
        self.cases = load_cases('fresh')
        self.rows = [dict(source='synthetic', arm=arm, n=i, lang=lang, pcm='a'*64, requests=0,
                          samples=16000, rss=1, total=2, asr=1, offers=0, flags=0, segments=1,
                          blocked=0, errors=0, missed='0'*len(tags), digits_errors=0,
                          digits_missed='0'*len(tags))
                     for i,(lang, _,tags,_) in self.cases.items() for arm in 'AB']

    def check(self, rows):
        return verify(rows, self.cases, ['synthetic'], 'AB')

    def test_coverage(self):
        report = summary(self.check(self.rows)['synthetic','A'], self.cases)
        self.assertEqual((36, 116, [0,18], [0,10]),
                         (report['complete'],report['facts'],report['by_tag']['neg'],report['by_tag']['fix']))

    def test_last_value_is_not_the_last_tag(self):
        # #35: name, first amount, correction, final amount, currency.
        items = self.check(self.rows)['synthetic','A']
        items[35]['missed'] = '00001'
        items[35]['digits_missed'] = '00010'
        self.assertEqual(summary(items, self.cases)['repairs'],
                         dict(n=10, lost_first=0, lost_marker=0, lost_final=0, complete=10))
        self.assertEqual(summary(items, self.cases, 'digits_')['repairs'],
                         dict(n=10, lost_first=0, lost_marker=0, lost_final=1, complete=9))

    def test_pairs(self):
        for rows in (self.rows[1:], self.rows + self.rows[-1:]):
            with self.assertRaises(ValueError):
                self.check(rows)

    def test_signal_guard_is_an_outcome(self):
        data = copy.deepcopy(self.rows)
        lost = data[0]
        _, words, tags, _ = self.cases[lost['n']]
        lost.update(blocked=1, segments=0, asr=0, errors=words, digits_errors=words,
                    missed='1'*len(tags), digits_missed='1'*len(tags))
        report = summary(self.check(data)['synthetic','A'], self.cases)
        self.assertEqual((report['complete'], report['no_signal'], report['lost']), (35, 1, len(tags)))
        for key, value in [('blocked',0), ('asr',1), ('segments',1), ('flags',1), ('missed', '01')]:
            altered = copy.deepcopy(data)
            altered[0][key] = value
            with self.assertRaises(ValueError):
                self.check(altered)

    def test_bad_control(self):
        for field, value in dict(requests=1, pcm='b'*64, samples=16100, errors=-1, blocked=1,
                                 missed='000', digits_errors=2, rss=float('nan'), segments=2,
                                 asr=3, offers=1, lang='uk').items():
            with self.subTest(field=field):
                altered = copy.deepcopy(self.rows)
                altered[0][field] = value
                with self.assertRaises(ValueError):
                    self.check(altered)


if __name__ == '__main__':
    unittest.main()
