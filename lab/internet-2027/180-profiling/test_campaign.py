import pathlib, sqlite3, tempfile, unittest
import campaign as c

class Verifier(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.p=pathlib.Path(self.t.name)/'x.db'
        with sqlite3.connect(self.p) as db:
            db.executescript("create table events(seq,t,kind,subject,payload);create table meta(key,value);insert into meta values('now','1440');")
            db.executemany('insert into events values(?,?,?,?,?)',[(1,0,'born',1,'{"type":"born","id":1}'),(2,8,'reflected',1,'{"type":"reflected","id":1}'),(3,9,'action_resolved',1,'{"type":"action_resolved","id":1,"intent":"walk","actions":[{"ok":true,"effects":[[1,{"cash":4}]]}]}')])
        self.base=c.digest(self.p)
    def change(self,sql):
        with sqlite3.connect(self.p) as db: db.execute(sql)
        x=c.digest(self.p)
        with self.assertRaises(ValueError): c.require_equal([self.base,x])
        return x
    def test_same_counts_different_decision(self):
        x=self.change("update events set t=9 where seq=2")
        self.assertEqual(x['kinds'],self.base['kinds'])
        self.assertNotEqual(x['decisions'],self.base['decisions'])
    def test_clock_not_lost(self):
        self.change("update meta set value='1439'")
    def test_non_decision_still_changes_journal(self):
        x=self.change("update events set t=1 where seq=1")
        self.assertEqual(x['decisions'],self.base['decisions'])
    def test_dangling_subject_rejected_even_if_both_copies_equal(self):
        with sqlite3.connect(self.p) as db: db.execute("update events set subject=2 where seq=2")
        with self.assertRaisesRegex(ValueError,'owner'): c.digest(self.p)
    def test_gap_rejected(self):
        with sqlite3.connect(self.p) as db: db.execute("delete from events where seq=2")
        with self.assertRaisesRegex(ValueError,'gap'): c.digest(self.p)
    def test_rank(self):
        self.assertEqual(c.quant(list(range(1,32)),.95),30)
        self.assertEqual(c.quant(list(range(31,0,-1)),.5),16)
    def test_empty_case_not_pass(self):
        with self.assertRaises(ValueError): c.require_equal([])
if __name__=='__main__': unittest.main()
