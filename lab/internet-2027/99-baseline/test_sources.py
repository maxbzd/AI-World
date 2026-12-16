"""Requires the Git objects in pins.json. No imports of other agents' code."""
import unittest

from control import audience, history, mutations
from matrix import attention, catalog, read, registry, shell


class Pinned(unittest.TestCase):
    def test_sensitivity(self):
        changes = mutations(read(93, 'history/measured/clean-trace.json'), read(81, 'core/contract.json'))
        self.assertEqual({k: v['rejected_as'] for k, v in changes.items()},
                         {k: k for k in ('time', 'world_id', 'amount', 'visibility')})

    def test_approval_does_not_publish(self):
        d = read(81, 'core/contract.json')
        d['public']['posts'].append(d['approved']['posts'][0])
        with self.assertRaisesRegex(ValueError, 'access'):
            audience(d)

    def test_revocation_includes_preview(self):
        d = read(81, 'core/contract.json')
        d['after_revocation']['preview'] = d['approved']['posts'][0]['text']
        with self.assertRaisesRegex(ValueError, 'access'):
            audience(d)

    def test_hidden_empty_counter(self):
        d = read(81, 'core/contract.json')
        d['locked']['post_count'] = 0
        with self.assertRaisesRegex(ValueError, 'access'):
            audience(d)

    def test_bad_reference(self):
        d = read(93, 'history/measured/clean-trace.json')
        d['links'][5]['source_refs'] = d['links'][2]['source_refs']
        with self.assertRaisesRegex(ValueError, 'references'):
            history(d)

    def test_mismatched_replay(self):
        d = read(93, 'history/measured/pilot-trace.json')
        d['before']['journal_fnv'] = d['control']['journal_fnv']
        with self.assertRaisesRegex(ValueError, 'replay'):
            history(d)

    def test_charge_without_approval(self):
        d = read(95, 'attention/trace.jsonl')
        d[2]['guest']['amount_minor'] = 1
        with self.assertRaisesRegex(ValueError, 'guest'):
            attention(d)

    def test_overlap(self):
        d = read(95, 'attention/trace.jsonl')
        d[1]['after']['slot']['start_minute'] -= 1
        with self.assertRaisesRegex(ValueError, 'slot'):
            attention(d)

    def test_same_total_wrong_account(self):
        d = read(92, 'registry/evidence.jsonl')
        d[0]['after_cash'][0] -= 1
        d[0]['after_cash'][1] += 1
        with self.assertRaisesRegex(ValueError, 'amount'):
            registry(d)

    def test_lost_replay(self):
        d = read(97, 'catalog/measurements.csv')
        d[-1]['income_minor'] = '0'
        with self.assertRaisesRegex(ValueError, 'restart'):
            catalog(d)

    def test_lost_viewport(self):
        d = read(98, 'shell/results.json')
        d['fresh'].pop()
        with self.assertRaisesRegex(ValueError, 'viewport'):
            shell(d)


if __name__ == '__main__':
    unittest.main()
