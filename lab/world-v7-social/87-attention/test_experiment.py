"""Checks for the independent observer, not an implementation of #81 or #83."""
import json
import unittest
from copy import deepcopy

from experiment import DAY, END, repeats


def observation(post, start, *, follows=False):
    return dict(start=start, end=start + 1, post=post, published=start - 30,
                confirmed=None if follows else 9, following=follows)


class Windows(unittest.TestCase):
    def test_excludes_incomplete_windows(self):
        for n in (7, 30):
            for delta in (-1, 0, 1):
                first = observation(1, END - n*DAY - 1 + delta)
                self.assertEqual(repeats({(2,11):[first]}, n, True)[:2], (int(delta<=0),0))

    def test_no_favorable_rounding_or_old_article(self):
        x = observation(10, DAY)
        y = observation(11, x["end"] + 7*DAY, follows=True)
        for change in (dict(start=y["start"]-1), dict(post=10), dict(published=x["end"]),
                       dict(end=END+1)):
            z = dict(y, **change)
            self.assertEqual(repeats({(3,21):[x,z]}, 7, True)[:2], (1,0))
        self.assertEqual(repeats({(3,21):[x,y,y]}, 7, True)[:2], (1,1))

    def test_other_outlet_or_person_does_not_create_a_repeat(self):
        x = observation(10, DAY)
        y = observation(11, x["end"] + 30*DAY, follows=True)
        reads = {(3,11):[x], (3,21):[y], (4,11):[y]}
        self.assertEqual(repeats(reads, 30, True)[:2], (1,0))

    def test_silent_second_read_is_not_a_subscription(self):
        x = dict(observation(10, DAY), confirmed=None)
        y = dict(observation(11, x["end"] + 30*DAY), confirmed=None)
        reads = {(3,11):[x,y]}
        self.assertEqual(repeats(reads, 30, True)[:2], (0,0))
        self.assertEqual(repeats(reads, 30, False)[:2], (1,1))


class ContractProjection(unittest.TestCase):
    # These are input snapshots supplied by a synthetic host. They exercise
    # what the reader may consume, not a second write API or an event log.
    def test_duplicate_like_reply_and_private_forward_add_no_reader(self):
        state = {"accounts":[{"app_id":4,"account_id":11,"handle":"same","known":[2,3,4]},
                             {"app_id":5,"account_id":21,"handle":"same","known":[3,4,5,6]}],
                 "public":101,"restricted":102,"likes":[],"reply":None,"recipient":None}
        def visible(snapshot, viewer):
            ids = [snapshot["public"]]
            if viewer in snapshot["accounts"][0]["known"]:
                ids.append(snapshot["restricted"])
            return ids

        def check(snapshot):
            known = [set(x["known"]) for x in snapshot["accounts"]]
            self.assertEqual((sum(map(len,known)),len(set.union(*known))), (7,5))
            self.assertEqual(visible(snapshot,3), [101,102])
            self.assertEqual(visible(snapshot,7), [101])
            self.assertNotIn(2, known[1])

        check(state)
        for change in (dict(likes=[3]),dict(likes=[3]),dict(likes=[]),
                       dict(reply=dict(actor=4,parent_id=29)),dict(recipient=7,shared_by=2)):
            state.update(change)
            check(state)
        restored = json.loads(json.dumps(state))
        self.assertEqual(restored,state)
        check(restored)
        revoked = deepcopy(restored)
        revoked["accounts"][0]["known"].remove(3)
        self.assertEqual(visible(revoked,3), [101])
        self.assertIn(3, revoked["accounts"][1]["known"])


if __name__ == "__main__":
    unittest.main()
