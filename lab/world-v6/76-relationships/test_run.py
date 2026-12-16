#!/usr/bin/env python3
"""Negative controls for the study counters. Run with python -B test_run.py."""
import copy
import unittest
import run


class Counters(unittest.TestCase):
    def setUp(self):
        self.rows = []
        fields = ('asks accepted blocked refusals denied_by_status not_ready partial mutual '
                  'meetings attended warm joint joint_shown joint_warm joint_pairs repeat_joint '
                  'friends asymmetric_friends friends_after_no pairs same alive paired '
                  'alone_paired inside_pause offers splits deaths_in_pair')
        fields += ' ' + ' '.join(who + '_' + what for who in ('sender', 'recipient')
                                 for what in ('pause', 'contacts', 'time', 'preference', 'trust'))
        for s, n, d, arm in run.jobs('pilot'):
            self.rows.append(dict(seed=s, n=n, days=d, arm=arm, initial=str(s),
                                  metrics=dict.fromkeys(fields.split(), 0)))
        run.audit(self.rows, 'pilot')

    def bad(self, arm, **values):
        i = run.ARMS.index(arm)
        rows = copy.deepcopy(self.rows)
        rows[i]['metrics'].update(values)
        with self.assertRaises(ValueError):
            run.audit(rows, 'pilot')

    def test_no_missing_world(self):
        with self.assertRaises(ValueError):
            run.audit(self.rows[:-1], 'pilot')

    def test_no_substitution(self):
        self.rows[1]['initial'] = 'another-world'
        with self.assertRaises(ValueError):
            run.audit(self.rows, 'pilot')

    def test_negative_or_fractional(self):
        self.bad('D', asks=-1)
        self.bad('D', friends=1.5)

    def test_no_consent_fabricated(self):
        self.bad('S', asks=1, partial=1, recipient_time=1, accepted=1, pairs=1, alive=2, paired=2)

    def test_missing_refusal_cause(self):
        self.bad('D', asks=1, partial=1, refusals=1)

    def test_not_attendance(self):
        self.bad('D', meetings=3, joint=3, joint_pairs=1, repeat_joint=1)
        self.bad('D', meetings=1, warm=1)

    def test_legacy_not_forced_through_new_filter(self):
        self.rows[0]['metrics'].update(asks=1, accepted=1, not_ready=1, sender_contacts=1,
                                        pairs=1, alive=2, paired=2)
        run.audit(self.rows, 'pilot')

    def test_missing_split_or_death(self):
        self.bad('E', accepted=1, mutual=1, asks=1, pairs=1, alive=2, paired=0)
        for exit_reason in ('splits', 'deaths_in_pair'):
            m = self.rows[1]['metrics']
            m.update(accepted=1, mutual=1, asks=1, pairs=1, alive=2, paired=0)
            m[exit_reason] = 1
            run.audit(self.rows, 'pilot')
            m[exit_reason] = 0

    def test_people_count(self):
        self.bad('M', alive=3, paired=1)
        self.bad('M', alive=1, paired=2)
        self.bad('M', alone_paired=1)

    def test_pace_series_is_disjoint_and_preserves_controls(self):
        controls = run.jobs('study')
        extra = run.jobs('reserve')
        self.assertEqual(len(extra), 480)
        self.assertEqual(len(run.jobs('pace-owner')), 40)
        self.assertTrue({s for s, *_ in controls}.isdisjoint({s for s, *_ in extra}))
        self.assertEqual({arm for *_, arm in extra}, set('AMSEDXRZPQ'))

    def test_modes(self):
        self.bad('M', offers=1)
        self.bad('X', asks=1, accepted=1, mutual=1, pairs=1, same=1, alive=2, paired=2)
        self.bad('Z', asks=1, mutual=1, accepted=1, pairs=1, alive=2, paired=2)
        self.bad('D', inside_pause=1)


if __name__ == '__main__':
    unittest.main()
