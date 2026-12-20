"""Unit tests for archive transport; fake replay is an explicit layer boundary, NOT game acceptance."""
import contextlib, importlib.util, json, sqlite3, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
here=Path(__file__).resolve().parents[3]/'scripts/storage181.py'
spec=importlib.util.spec_from_file_location('storage181',here);s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
class Storage(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.db=self.root/'source.db';self.z=self.root/'copy.zip';self.out=self.root/'dest.db'
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.executescript("CREATE TABLE events(seq INTEGER PRIMARY KEY,kind TEXT,subject INTEGER); INSERT INTO events VALUES(1,'born',1);")
        def fake(db,*ignored):
            with contextlib.closing(s.read_con(db)) as c:
                return {'events':c.execute('SELECT count(*) FROM events').fetchone()[0], 'history':None,'world_digest':'fixture'}
        self.verify=patch.object(s,'inspect',side_effect=fake);self.verify.start();self.addCleanup(self.verify.stop)
    def create(self):return s.create(self.db,self.z,None,None,4<<20)['archive_sha256']
    def restore(self,h):return s.restore(self.z,h,self.out,None,None,4<<20)
    def test_wal_and_derived_index(self):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.execute("INSERT INTO events VALUES(2,'born',2)");c.commit()
            h=self.create()
            c.execute("INSERT INTO events VALUES(3,'born',3)");c.commit()
        self.restore(h)
        with contextlib.closing(s.read_con(self.out)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM events').fetchone()[0],2)
            self.assertEqual([r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='index' ORDER BY name")],['events_kind','events_subject'])
        self.assertEqual(self.z.stat().st_mode&0o077,0)
    def test_stale_pin_no_replace_and_orphan_sidecar(self):
        h=self.create()
        with self.assertRaises(ValueError):self.restore('f'*64)
        self.assertFalse(self.out.exists()); Path(str(self.out)+'-journal').touch()
        with self.assertRaises(ValueError):self.restore(h)
        self.assertFalse(self.out.exists()); Path(str(self.out)+'-journal').unlink()
        self.out.write_text('not sqlite')
        with self.assertRaises(ValueError):self.restore(h)
        self.assertEqual(self.out.read_text(),'not sqlite')
    def test_sqlite_full_isolated_database_only(self):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            pages=c.execute('PRAGMA page_count').fetchone()[0]
            c.execute(f'PRAGMA max_page_count={pages}')
            with self.assertRaises(sqlite3.OperationalError) as error:c.execute("INSERT INTO events VALUES(2,zeroblob(1000000),1)")
            self.assertEqual(error.exception.sqlite_errorcode,sqlite3.SQLITE_FULL)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM events').fetchone()[0],1)
        self.restore(self.create())
    def test_unknown_member_and_version(self):
        self.create()
        with zipfile.ZipFile(self.z) as z:
            db=z.read('world.db');m=json.loads(z.read('manifest.json'))
        for extra,version in [(True,s.FORMAT),(False,'future')]:
            with zipfile.ZipFile(self.z,'w') as z:
                z.writestr('world.db',db);z.writestr('manifest.json',json.dumps({**m,'format':version}))
                if extra:z.writestr('unexpected-member','ignored?')
            with self.assertRaises(ValueError):self.restore(s.filehash(self.z))
            self.assertFalse(self.out.exists())
    def test_invalid_existing_index(self):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE INDEX events_kind ON events(subject)')
        with self.assertRaises(ValueError):self.create()
        self.assertFalse(self.z.exists());self.assertFalse(self.out.exists())
if __name__=='__main__':unittest.main()
