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

    def test_pairs(self):
        for rows in (self.rows[1:], self.rows + self.rows[-1:]):
            with self.assertRaises(ValueError):
                self.check(rows)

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
