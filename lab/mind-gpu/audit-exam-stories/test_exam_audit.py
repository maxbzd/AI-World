"""Independent checks of the OPEN custodian procedure on invented markers only."""
from pathlib import Path
import contextlib
import copy
import io
import unittest
import control as c

class Audit(unittest.TestCase):
    def fixture(self):
        # Use public module's normal fixture creation only; no private material exists.
        import test_control as public
        x = public.Controls()
        x.setUp()
        for function, args, kwargs in x._cleanups:
            self.addCleanup(function, *args, **kwargs)
        return x

    def test_public_source_ref_and_content_have_both_been_pinned(self):
        x = self.fixture()
        for entry in ('revision', 'sha256'):
            m = copy.deepcopy(x.m)
            row = next(v for v in m['sources'] if v['role'] == 'old_train')
            row[entry] = '1'*len(row[entry])
            x.write('inventory.json', m)
            fresh_sheet = c.digest(c.canonical(m['sources']))
            with self.assertRaises(c.Stop):
                c.candidates(c.Vault(x.root, fresh_sheet, x.plan_pin))

    def test_custody_commit_changes_with_two_language_rubric(self):
        x = self.fixture()
        before = c.run(x.v, 'prepare')
        x.cases[0]['rubric_uk'] += ' DIFFERENT MARKER'
        x.write('cases.json', x.cases)
        after = c.run(x.v, 'prepare')
        self.assertNotEqual(before, after)
        self.assertEqual(set(after), {'private_review_binding'})

    def test_public_fixture_markers_not_present_in_safe_aggregate(self):
        x = self.fixture()
        selection = x.registered()
        grades = x.grade(selection)
        out = x.summary(selection, grades)
        receipt = selection['commitment']
        self.assertEqual(set(out), {'outcome', 'percent_band'})
        self.assertEqual(out['percent_band'], [80,90])
        serialized = c.canonical(out)
        for word in (receipt, x.guard['custodian'], 'reader-a', 'placeholder', 'sentinel'):
            self.assertNotIn(word.encode(), serialized)

    def test_uncertain_manual_semantic_relation_blocks_freeze(self):
        x = self.fixture()
        reviews = x.prepared()
        for reader in reviews['ballots']:
            reviews['ballots'][reader][0]['decision'] = 'uncertain'
        x.write('reviews.json', reviews)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = c.main(['freeze', str(x.root), x.v.approved_sources, x.plan_pin])
        self.assertEqual((code, out.getvalue()), (2, '{"outcome":"blocked"}\n'))

    def test_aggregate_never_turns_missingness_into_an_incorrect_vote(self):
        x = self.fixture()
        selection = x.registered()
        g = x.grade(selection)
        g['grades'][x.cases[-1]['id']] = None
        x.write('retired.json', g)
        self.assertEqual(x.summary(selection, g), {'outcome':'incomplete'})

    def test_formally_similar_canonical_case_needs_exclusion(self):
        x = self.fixture()
        x.cases[0]['taxonomy'] = dict(x.cases[1]['taxonomy'], family='renamed-family')
        x.write('cases.json', x.cases)
        with self.assertRaises(c.Stop):
            c.candidates(x.v)

    def test_approval_roles_are_not_interchangeable(self):
        x = self.fixture()
        deployment = x.registered()
        outcome = x.grade(deployment)
        selection_pin, report_pin = x.pin(deployment), x.pin(outcome)
        with self.assertRaises(c.Stop):
            c.run(x.v, 'retired-summary', report_pin, selection_pin)
        self.assertFalse((x.root/'retirement.lock').exists())
        self.assertEqual(x.summary(deployment, outcome)['outcome'], 'retired')

    def test_pending_selection_does_not_publish_a_band(self):
        x = self.fixture()
        deployment = x.selection(x.frozen())
        outcome = x.grade(deployment)
        with self.assertRaises((c.Stop, FileNotFoundError)):
            x.summary(deployment, outcome)
        self.assertFalse((x.root/'retirement.lock').exists())

    def test_incompatible_approved_plan_rejected_before_freeze(self):
        x = self.fixture()
        x.prepared()
        other = dict(x.plan, selection_rule_sha256='8'*64)
        x.write('evaluation-plan.json', other)
        with self.assertRaises(c.Stop):
            c.run(x.v, 'freeze')
        self.assertFalse((x.root/'frozen.lock').exists())

if __name__ == '__main__':
    unittest.main()
