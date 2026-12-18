"""Report checks must reject altered evidence rather than accept a plausible total."""
import copy
import json
from pathlib import Path
import unittest

from audit import verify


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((Path(__file__).parent/"pilot.json").read_text())

    def test_original(self):
        self.assertEqual(verify(self.data, [158001,158002]), 2)

    def test_cli_links_on_new_receipts(self):
        for c in self.data["cli"]:
            c["boundary_booking_ids"] = [c["booking"]] * 2
        self.assertEqual(verify(self.data, [158001,158002]), 2)
        c = self.data["cli"][0]
        c["boundary_booking_ids"][-1] -= 2  # earlier, canceled hold; same cash amount
        with self.assertRaisesRegex(ValueError, "CLI source booking"):
            verify(self.data, [158001,158002])
        c["boundary_booking_ids"][-1] += 2
        c["actors"]["guest"] += 1
        with self.assertRaisesRegex(ValueError, "CLI identity"):
            verify(self.data, [158001,158002])

    def test_corrupt(self):
        for field, change in [
            ("omitted seed", lambda d: d["cases"].pop()),
            ("cli duplicate", lambda d: d["cli"].append(d["cli"][0])),
            ("wrong refund", lambda d: d["cases"][0]["move"]["steps"][1]["record"].update(paid_minor=0)),
            ("unlinked receipt", lambda d: d["cases"][0]["visit"]["booking"].update(event_refs=[])),
            ("wrong owner", lambda d: d["cases"][1]["visit"]["steps"][0]["record"].update(recipient=-1)),
            ("wrong destination", lambda d: d["cases"][0]["move"]["districts"].__setitem__(1,"other")),
            ("lost ownership", lambda d: d["cases"][1]["visit"]["retained"].__setitem__(1,False)),
            ("other replay", lambda d: d["cases"][0]["repeat"].update(sha256="0"*64)),
            ("meetings", lambda d: d["summary"]["visit"].update(meets=0)),
        ]:
            with self.subTest(field=field):
                d=copy.deepcopy(self.data)
                change(d)
                with self.assertRaises(ValueError):
                    verify(d,[158001,158002])


if __name__=="__main__":
    unittest.main()
