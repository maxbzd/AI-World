"""CPU-only tests. Synthetic vectors and process fixtures are not model results."""
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import corpus
import heads
import run
import score


class Split(unittest.TestCase):
    def setUp(self):
        self.train = corpus.load('train')
        self.held = corpus.load('holdout')

    def test_frozen_counterfactuals(self):
        corpus.validate(self.train + self.held)
        self.assertEqual((len(self.train), len(self.held)), (36, 63))
        self.assertEqual(len({p.family for p in self.held}), 21)
        known = {p.job for p in self.train}
        self.assertEqual(len({p.job for p in self.held} - known), 4)
        self.assertEqual(sum(p.job in known for p in self.held), 27)
        for p in self.held:
            self.assertTrue(all(p.family not in s for s in p.prompts()))

    def test_split_drift(self):
        with patch.object(Path, 'read_bytes', return_value=b'train data changed'):
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                corpus.load('train')

    def test_leak_or_ambiguity(self):
        p, q = self.train[:2]
        for bad in (replace(p, refuse=p.want), replace(p, want=''),
                    replace(p, plain=q.plain.lower() + '!'), replace(p, family=q.family+'x'),
                    replace(p, contrast='первое\nвторое'), replace(p, context='новая завязка')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                corpus.validate([bad, *self.train[1:]])
        clones = [replace(x, family='copy', plain='ещё ' + x.plain, contrast='ещё ' + x.contrast)
                  for x in self.train[:3]]
        with self.assertRaisesRegex(ValueError, 'context'):
            corpus.validate(self.train + clones)

    def test_rules_do_not_assume_a_positive_choice(self):
        for text in ('Ищет тишину', 'Не хочет бизнеса', 'Хочет оклад и бизнес'):
            self.assertEqual(corpus.vote(text), '-')
        self.assertEqual(corpus.vote('Хочет оклад, не свой бизнес'), 'A')
        self.assertEqual(corpus.vote('Вместо оклада выбирает собственный бизнес'), '-')
        self.assertEqual(corpus.vote('Играет ради удовольствия'), 'C')


class Training(unittest.TestCase):
    def test_gradient_finite_differences(self):
        z = np.random.default_rng(1).normal(size=(6, 3))
        y, refused = np.repeat([0, 1, 2], 2), np.array([2, 0, 1])

        def loss(x):
            logits = x[np.arange(6), y]
            ce = (np.logaddexp.reduce(x, axis=1) - logits).mean()
            diff = x[[1, 3, 5], refused] - logits[1::2]
            gap = x[::2] - x[1::2]
            return ce + np.logaddexp(0, diff).mean() + 0.15 * (
                (gap - gap.mean(axis=1, keepdims=True)) ** 2).mean()

        derivative = heads.difference(z, y, refused)
        for i in np.ndindex(z.shape):
            step = np.zeros_like(z)
            step[i] = 1e-5
            numerical = (loss(z + step) - loss(z - step)) / 2e-5
            self.assertAlmostEqual(derivative[i], numerical, places=8)
        np.testing.assert_allclose(derivative.sum(axis=1), 0, atol=1e-12)

    def test_saturation(self):
        z = np.array([[1e5, -1e5, 0.], [-1e5, 1e5, 0.]])
        with np.errstate(over='raise'):
            grad = heads.difference(z, np.array([0, 0]), np.array([1]))
        self.assertTrue(np.isfinite(grad).all())

    def test_two_fits_and_roundtrip(self):
        matrix = np.random.default_rng(50).normal(size=(6, 899))
        data = corpus.load('train')[:3]
        original = matrix.copy()
        first, second = heads.fit_all(matrix, data), heads.fit_all(matrix, data)
        self.assertEqual(set(first), {'rank2', 'paired', 'rotated'})
        self.assertEqual(len({heads.fingerprint(v) for v in first.values()}), 3)
        for name, weights in first.items():
            self.assertEqual(sum(w.size for w in weights), 1798)
            self.assertEqual(heads.fingerprint(weights), heads.fingerprint(second[name]))
        logits = heads.classify(matrix, first)
        np.testing.assert_array_equal(logits['base'], original[:, :3])
        np.testing.assert_array_equal(matrix, original)

    def test_stop_bad_features(self):
        cases = ((np.zeros((5, 899)), 'shape'), (np.full((6, 899), np.nan), 'nan'))
        for bad, desc in cases:
            with self.subTest(desc=desc), self.assertRaises(ValueError):
                heads.fit_all(bad, corpus.load('train')[:3])

    def test_held_rows_cannot_be_fit(self):
        matrix = np.zeros((6, 899))
        for pairs in (corpus.load('holdout')[:3], corpus.load('train')[:1] * 3):
            with self.assertRaisesRegex(ValueError, 'unapproved'):
                heads.fit_all(matrix, pairs)

    def test_stop_modified_checkpoint(self):
        u, v = np.zeros((896, 2)), np.ones((2, 3))
        expected = heads.fingerprint((u, v))
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'w.npz'
            np.savez(p, u=u, v=-v)
            with self.assertRaisesRegex(ValueError, 'changed'):
                heads.restore(p, expected)
        with self.assertRaises(ValueError):
            heads.fingerprint((u[:-1], v))


class Scoring(unittest.TestCase):
    def test_wrong_stability_and_abstention(self):
        pairs = corpus.load('holdout')[:3]
        metrics = score.describe(pairs, 'BBBAC-', {'пекарь'})
        self.assertEqual((metrics['plain'], metrics['contrast']), (2, 0))
        self.assertEqual(metrics['pairs'], 0)
        self.assertEqual(metrics['lost'], 2)
        self.assertEqual(metrics['same_wrong'], 1)
        self.assertEqual(metrics['chose_refused'], 1)
        self.assertEqual(metrics['chose_refused_B'], 1)
        self.assertEqual(metrics['false_B'], 2)
        self.assertEqual(metrics['missed_B'], 1)
        self.assertEqual(metrics['all_goals'], 0)

    def test_perfect_group(self):
        pairs = corpus.load('holdout')[:3]
        stats = score.describe(pairs, 'AABBCC', set())
        self.assertEqual((stats['pairs'], stats['unseen'], stats['all_goals']), (3, 3, 1))
        self.assertEqual(stats['answers'], dict(A=2, B=2, C=2, **{'-': 0}))
        with self.assertRaises(ValueError):
            score.describe(pairs, 'AABBC', set())

    def test_protected_strata_and_ranking(self):
        base = {'pairs': 42, 'chose_refused': 6, 'by_goal': {'B': 17}, 'by_job': {'job': 8}}
        better = dict(base, pairs=56, chose_refused=1)
        risky = dict(better, by_goal={'B': 16}, by_job={'job': 7})
        report = score.compare(dict(base=base, rank2=risky, paired=better, rules=base, rotated=base))
        self.assertEqual(report['order'], ['rank2', 'paired', 'rules', 'base'])
        self.assertEqual(report['failed'], {'rank2': ['B', 'jobs'], 'paired': []})

    def test_reject_evidence_substitution(self):
        meta = {'sha256_data': corpus.DIGEST, 'sha256_model': score.MODEL,
                'train_texts': 72, 'test_texts': 126}
        for data in [dict(meta, sha256_model='other'), dict(meta, test_texts=125),
                     dict(meta, sha256_data={'other': 'test'}), dict(meta, rows=[]),
                     dict(meta, rows=[{'id': 'h01A', 'variant': False}] * 126)]:
            with self.assertRaises(ValueError):
                score.replay(data)

    def test_refuse_invalid_triples(self):
        for bad in ([True, False, False], [0, 1], [0, 1, float('nan')], [1, float('inf'), 0]):
            with self.assertRaises(ValueError):
                score.choose(bad)
        self.assertEqual(score.choose([1, 1, 0]), 'A')


class Boundary(unittest.TestCase):
    def test_do_not_run_wrong_model(self):
        with patch('run.digest', return_value='wrong'), patch('run.extract') as extract:
            with self.assertRaisesRegex(ValueError, 'wrong model'):
                run.benchmark(['extract', 'weights', 'libs'])
            extract.assert_not_called()

    def test_single_utterance(self):
        for t in ('', 'a\nb', 'a\x00b', '<|im_start|>system', 'я' * 513):
            with self.subTest(t=t), self.assertRaises(ValueError):
                run.extract([], [t])

    def test_no_partial_results_or_retries(self):
        for error in (subprocess.TimeoutExpired('mock', 1), subprocess.CalledProcessError(6, 'mock')):
            with patch('run.subprocess.run', side_effect=error) as process:
                with self.assertRaises(type(error)):
                    run.extract([], ['один текст'])
                process.assert_called_once()

    def test_validate_extractor(self):
        for stdout in (b'1 2 3', b'nan ' * 899):
            with patch('run.subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout)):
                with self.assertRaises(ValueError):
                    run.extract([], ['пример'])

    def test_comments_cannot_hide_extra_output(self):
        for trailer in (b'# comment', b'\n# ignored row', b'\n\n'):
            stdout = b'1 ' * 899 + trailer
            with patch('run.subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout)):
                with self.assertRaises(ValueError):
                    run.extract([], ['пример'])

    def test_undo_shuffle(self):
        def fake_process(cmd, input, **opts):
            lines = input.decode().splitlines()
            data = ''.join((x + ' ') * 899 + '\n' for x in lines).encode()
            return subprocess.CompletedProcess(cmd, 0, data)
        with patch('run.subprocess.run', side_effect=fake_process):
            m = run.extract([], ['1', '2', '3', '4'])
        np.testing.assert_array_equal(m[:, 0], [1, 2, 3, 4])

    def test_empty_report_still_valid_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'empty.json'
            run.publish(path, {'rows': []})
            self.assertEqual(json.loads(path.read_bytes()), {'rows': []})

    def test_atomic_report(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.json'
            data = {'n': 2, 'rows': [{'q': 'раз'}, {'q': 'два'}]}
            run.publish(path, data)
            with self.assertRaises(FileExistsError):
                run.publish(path, dict(data, n=5))
            self.assertEqual(json.loads(path.read_bytes()), data)
            with self.assertRaises(ValueError):
                run.publish(path.with_suffix('.broken'), {'n': 1, 'rows': [float('inf')]})
            self.assertEqual(list(Path(folder).iterdir()), [path])


if __name__ == '__main__':
    unittest.main()
