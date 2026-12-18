import unittest,tempfile
from balance import *
class Journal(unittest.TestCase):
    def make(self,d,records):
        p=Path(d)/'x';con=sqlite3.connect(p);con.execute('create table events(seq,t,kind,subject,payload)')
        for n,k,v in records:con.execute('insert into events values(?,0,?,null,?)',(n,k,json.dumps(v)))
        con.commit();con.close();return p
    def test_gap(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.make(d,[(4,'other',{})])
            with self.assertRaisesRegex(ValueError,'event gap'):ledger(p)
    def test_orphan(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.make(d,[(1,'action_resolved',dict(id=9,actions=[]))])
            with self.assertRaisesRegex(ValueError,'orphan'):ledger(p)
    def test_duplicate_birth(self):
        with tempfile.TemporaryDirectory() as d:
            b=dict(city='kyiv',id=3);p=self.make(d,[(1,'born',b),(2,'born',b)])
            with self.assertRaisesRegex(ValueError,'duplicate birth'):ledger(p)
    def test_busy_sidecar(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.make(d,[]);Path(str(p)+'-wal').write_bytes(b'incomplete')
            with self.assertRaisesRegex(ValueError,'open journal'):ledger(p)
    def test_checkpoint_committed_row(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.make(d,[(1,'other',{})])
            a=sqlite3.connect(p);a.execute('pragma journal_mode=wal');a.execute("insert into events values(2,0,'other',null,'{}')");a.commit()
            with self.assertRaises(ValueError):ledger(p)
            a.close();checkpoint(p);self.assertEqual(ledger(p)[1],2)
    def test_bad_time(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.make(d,[(1,'born',dict(city='kyiv',id=3)),(2,'action_resolved',dict(id=3,actions=[dict(primitive=dict(kind='buy'),minutes=-7,ok=True)]))])
            with self.assertRaisesRegex(ValueError,'negative time'):ledger(p)
if __name__=='__main__':unittest.main()

