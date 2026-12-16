"""Recorded answers, not inference. Exercise auditing without model or game."""
import json
from pathlib import Path
import unittest

from audit import audit
from score import replay


def recording():
    return json.loads(Path(__file__).with_name('evidence.json').read_text(encoding='utf8'))


class Evidence(unittest.TestCase):
    def test_full_replay_and_gate(self):
        data = recording()
        self.assertEqual(replay(data), data['result'])
        self.assertEqual(data['result']['order'][0], 'rules')
        self.assertIn('B', data['result']['failed']['paired'])
        self.assertIn('jobs', data['result']['failed']['rank2'])

    def test_diagnosis_is_not_a_fresh_model_result(self):
        data = recording()
        table, diagnostic = audit(data)
        self.assertEqual(len(table), 63)
        self.assertEqual(table['h06C']['paired'], 'CB')
        self.assertEqual(diagnostic['base']['filled_with'], {'B': 24})
        self.assertEqual(diagnostic['paired']['correct_then_forbidden_before_routing'], 12)
        self.assertEqual(data, recording())

    def test_mismatched_summary(self):
        data = recording()
        data['result']['scores']['rank2']['pairs'] = 63
        with self.assertRaisesRegex(ValueError, 'differ'):
            audit(data)
