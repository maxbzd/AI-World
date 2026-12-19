"""Synthetic, public marker tests for the audit's statistics."""
import unittest
import shortcut as a

class Stats(unittest.TestCase):
    def test_train_only_cutoff_independent_of_dev_labels(self):
        x=[11,12,18,19]
        y=[1,1,0,0]
        v=[5,6,28,29]
        r=a.fit(x,y,v,[0,0,1,1])
        s=a.fit(x,y,v,[1,1,0,0])
        self.assertEqual((r["op"],r["threshold"]),("<=",12))
        self.assertEqual(r["threshold"],s["threshold"])
        self.assertNotEqual(r["validation"],s["validation"])

    def test_no_positive_has_undefined_balanced_accuracy(self):
        self.assertIsNone(a.score([0,0],[0,0])["balanced_accuracy"])

    def test_different_class_sizes_dont_distort_balanced_metric(self):
        r=a.score([0,0,0,1],[0,0,0,0])
        self.assertEqual(r["accuracy"],.75)
        self.assertEqual(r["balanced_accuracy"],.5)

    def test_origin_differs_from_family(self):
        rows=[{"family_id":"shared","provenance":{"source_id":s}} for s in ("origin-a","origin-b")]
        self.assertEqual(a.distribution(rows,["ask","ask"]),
                         {"ask":{"rows":2,"origins":2,"families":1}})

    def test_no_fit_for_unsupported_defer_is_not_a_pass(self):
        x=[5,6,8,9]
        y=[0,0,0,1]
        z=a.fit(x,y,[1,2,10],[0,0,0])
        self.assertIsNone(z['validation']['balanced_accuracy'])

if __name__=='__main__':unittest.main()
