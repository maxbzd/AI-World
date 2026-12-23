"""Synthetic container tests. These never build, execute or represent a Windows binary."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(HERE/"scripts/windows188"))
import build as b
import accept as a


class Contract(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.stage=self.root/"stage";self.stage.mkdir()
        self.out=self.root/"incoming";self.out.mkdir()
        self.sha="ad"*20
        self.version="0.188.1"
        for n in b.MUST:
            p=self.stage/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(("fixture: "+n).encode())
        self.files={name:b.filehash(self.stage/name) for name in b.MUST}
        b.make_zip(self.stage,self.out/b.ZIP,self.files)
        self.assertFalse((self.stage/"portable.flag").exists())
        self.files["portable.flag"]=b.digest(b"Lab188\n")
        (self.out/b.SETUP).write_bytes(b"not an executable, packaging fixture only")
        self.man={"channel":"lab188","commit":self.sha,"version":self.version,"files":self.files}
        self.repin()
    def repin(self):
        self.man["artifacts"]={n:b.filehash(self.out/n) for n in (b.ZIP,b.SETUP)}
        p=self.out/"manifest.json";p.write_text(json.dumps(self.man));self.pin=b.filehash(p)
    def verify(self):return b.verify(self.out,self.sha,self.version,self.pin)
    def test_valid(self):self.assertEqual(self.verify()["commit"],self.sha)
    def test_copy_and_reload(self):
        dest=self.root/"download";shutil.copytree(self.out,dest)
        self.assertEqual(b.verify(dest,self.sha,self.version,self.pin),self.verify())
    def test_corrupt_then_restore(self):
        p=self.out/b.ZIP;old=p.read_bytes();p.write_bytes(old+b"bad")
        with self.assertRaisesRegex(ValueError,"artifact checksum"):self.verify()
        p.write_bytes(old);self.verify()
    def test_untrusted_manifest(self):
        self.pin="a"*64
        with self.assertRaisesRegex(ValueError,"manifest checksum"):self.verify()
    def test_wrong_channel_even_when_rehashed(self):
        self.man["channel"]="Preview";self.repin()
        with self.assertRaisesRegex(ValueError,"channel"):self.verify()
    def test_wrong_source(self):
        self.sha="bc"*20
        with self.assertRaisesRegex(ValueError,"SHA"):self.verify()
    def test_wrong_version(self):
        self.version="0.188.2"
        with self.assertRaisesRegex(ValueError,"version"):self.verify()
    def test_wrong_installer(self):
        (self.out/b.SETUP).write_bytes(b"different")
        with self.assertRaisesRegex(ValueError,"artifact checksum"):self.verify()
    def test_incomplete(self):
        del self.files["menu/menu.js"];self.repin()
        with self.assertRaisesRegex(ValueError,"incomplete"):self.verify()
    def test_resource_digest(self):
        self.files["menu/menu.js"]="0"*64;self.repin()
        with self.assertRaisesRegex(ValueError,"resource checksum"):self.verify()
    def test_unexpected_archive_member(self):
        with zipfile.ZipFile(self.out/b.ZIP,"a") as z:z.writestr("other.txt","x")
        self.repin()
        with self.assertRaisesRegex(ValueError,"inventory"):self.verify()
    def test_windows_incompatible_names(self):
        for n in ["CON.txt","folder/wrong.","folder/item:stream"]:
            with self.subTest(n=n):
                with zipfile.ZipFile(self.out/b.ZIP,"a") as z:z.writestr(b.PRODUCT+"/"+n,b"x")
                self.files[n]=b.digest(b"x");self.repin()
                with self.assertRaisesRegex(ValueError,"invalid Windows"):self.verify()
                del self.files[n]
                (self.out/b.ZIP).unlink()
                b.make_zip(self.stage,self.out/b.ZIP,b.MUST)
    def test_duplicate_case(self):
        with zipfile.ZipFile(self.out/b.ZIP,"a") as z:z.writestr(b.PRODUCT+"/MENU/MENU.JS","x")
        self.repin()
        with self.assertRaisesRegex(ValueError,"case-colliding"):self.verify()
    def test_version_bounds(self):
        for value in ["65536.1.0","0.01.1","x","1.1.1-beta"]:
            with self.assertRaises(ValueError):b.validate_version(value)
        b.validate_version("65535.1.0")
    def test_non_windows_fail_closed(self):
        if os.name=="nt":self.skipTest("Linux refusal is tested only on Linux")
        with self.assertRaises(SystemExit):b.build(self.root/"not-created",self.version)
        with self.assertRaisesRegex(RuntimeError,"disposable"):a.accept(self.out,self.version,self.sha,self.pin)
        self.assertFalse((self.root/"not-created").exists())


if __name__=="__main__":unittest.main(verbosity=2)
