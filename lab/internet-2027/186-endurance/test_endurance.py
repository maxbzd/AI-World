import json,sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch,Mock
from endurance import state,copy_db,native

class Endurance(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=self.root/'control.sqlite'
        with closing(sqlite3.connect(self.p)) as c:
            c.executescript("""create table meta(key text primary key,value text not null); create table events(seq integer primary key autoincrement,t integer,kind text,subject integer,payload text);
                               create table llm_calls(key text primary key,request text);insert into meta values ('now','1440');""")
            for tm,k,s,p in [(0,'world_created',None,dict(seed=71,start=0,residents=1)),(0,'born',1,dict(id=1)),(900,'action_resolved',1,dict(id=1)),(850,'reflected',1,dict(id=1))]:
                c.execute('insert into events(t,kind,subject,payload) values(?,?,?,?)',(tm,k,s,json.dumps(dict(type=k,**p))))
            c.commit()
    def inspect(self,p=None):return state(p or self.p,71,1,1440)
    def change(self,sql):
        with closing(sqlite3.connect(self.p)) as c: c.execute(sql);c.commit()
    def test_copy_includes_cache_and_headers(self):
        q=self.root/'copy.sqlite';self.change("insert into llm_calls values ('memo','a')");copy_db(self.p,q)
        self.assertEqual(self.inspect(),self.inspect(q));self.change("update llm_calls set request='b'")
        self.assertNotEqual(self.inspect()['sha256']['llm_calls'],self.inspect(q)['sha256']['llm_calls'])
    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):copy_db(self.p,self.p)
    def test_row_time_inversion_is_valid(self):self.assertEqual(self.inspect()['events'],4)
    def test_gap(self):
        self.change('delete from events where seq=2')
        with self.assertRaisesRegex(ValueError,'missing journal row'):self.inspect()
    def test_owner(self):
        self.change('update events set subject=101 where seq=3')
        with self.assertRaisesRegex(ValueError,'owner'):self.inspect()
    def test_wrong_kind(self):
        self.change("update events set kind='effects' where seq=4")
        with self.assertRaisesRegex(ValueError,'inconsistent'):self.inspect()
    def test_clock(self):
        with self.assertRaisesRegex(ValueError,'minute'):state(self.p,71,1,0)
    def test_seed(self):
        with self.assertRaisesRegex(ValueError,'world'):state(self.p,72,1,1440)
    def test_extra_tables(self):
        self.change('create table new_service(x)')
        with self.assertRaisesRegex(ValueError,'unknown'):self.inspect()
    def test_incomplete_payload(self):
        self.change("update events set payload='broken' where seq=3")
        with self.assertRaisesRegex(ValueError,'malformed'):self.inspect()
    def test_wrong_refusal(self):
        with patch('endurance.subprocess.run',return_value=Mock(returncode=1,stderr=b'no such file')):
            with self.assertRaisesRegex(ValueError,'different reason'):native(Path('cli'),Path('pack'),self.p,'report',fail=True)
    def test_uncommitted_wal(self):
        q=self.root/'copy.sqlite'
        with closing(sqlite3.connect(self.p)) as writer:
            writer.execute('pragma journal_mode=wal');writer.execute("insert into llm_calls values ('first','ok')");writer.commit()
            writer.execute("insert into llm_calls values ('second','not yet')");copy_db(self.p,q);writer.rollback()
        self.assertEqual(self.inspect(),self.inspect(q))
if __name__=='__main__':unittest.main()
