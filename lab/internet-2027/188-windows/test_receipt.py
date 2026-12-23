"""Mutation checks for each negative installer receipt, no fake Windows acceptance."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"scripts/windows188"))
import accept as a


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.install=Path(self.tmp.name)/"install";self.install.mkdir()
        self.shortcut=Path(self.tmp.name)/"AI World Lab 188.lnk";self.shortcut.write_bytes(b"fixture")
        self.db=Path(self.tmp.name)/"world.db";self.db.write_bytes(b"synthetic DB receipt")
        self.dbhash=a.filehash(self.db)
        self.m={"AIWorld-Lab188.exe":hashlib.sha256(b"fixture").hexdigest(),
                "menu/menu.js":hashlib.sha256(b"fixture").hexdigest(),"portable.flag":hashlib.sha256(b"Lab188\n").hexdigest()}
        for name in set(self.m)-{"portable.flag"}|a.INNO_REQUIRED:
            p=self.install/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"fixture")
        (self.install/"Lab188Identity.ini").write_text("[identity]\napp=AIWorld-Lab188-CA937DA2\n")
        self.reg=({"hive":"HKCU","install":str(self.install),
                   "uninstall":str(self.install/"unins000.exe"),
                   "name":a.PRODUCT+" version 0.188.1","version":"0.188.1"},)
    def test_control_installed(self):
        a.check_inventory(self.install,self.m,portable=False)
        a.check_registration(self.install,self.shortcut,self.install/a.EXE,self.reg,"0.188.1")
    def test_extra_file(self):
        (self.install/"packaging-extra.txt").write_bytes(b"foreign")
        with self.assertRaisesRegex(RuntimeError,"inventory"):a.check_inventory(self.install,self.m,portable=False)
    def test_uninstall_registration_required(self):
        with self.assertRaisesRegex(RuntimeError,"registration"):a.check_registration(self.install,self.shortcut,self.install/a.EXE,(),"0.188.1")
    def test_wrong_shortcut(self):
        with self.assertRaisesRegex(RuntimeError,"shortcut"):a.check_registration(self.install,self.shortcut,self.install/"stable.exe",self.reg,"0.188.1")
    def test_bad_marker(self):
        (self.install/"Lab188Identity.ini").write_text("[identity]\napp=other\n")
        with self.assertRaisesRegex(RuntimeError,"marker"):a.check_inventory(self.install,self.m,portable=False)
    def remove_owned_fixture(self):
        for p in self.install.rglob("*"):
            if p.is_file():p.unlink()
        self.shortcut.unlink()
    def test_clean_uninstall(self):
        self.remove_owned_fixture()
        a.check_uninstalled(self.install,self.shortcut,(),self.db,self.dbhash)
    def test_leftover_menu(self):
        self.remove_owned_fixture()
        (self.install/"menu/menu.js").write_bytes(b"residual")
        with self.assertRaisesRegex(RuntimeError,"files"):a.check_uninstalled(self.install,self.shortcut,(),self.db,self.dbhash)
    def test_leftover_shortcut(self):
        self.remove_owned_fixture();self.shortcut.write_bytes(b"residual")
        with self.assertRaisesRegex(RuntimeError,"shortcut"):a.check_uninstalled(self.install,self.shortcut,(),self.db,self.dbhash)
    def test_leftover_registration(self):
        self.remove_owned_fixture()
        with self.assertRaisesRegex(RuntimeError,"registration"):a.check_uninstalled(self.install,self.shortcut,self.reg,self.db,self.dbhash)
    def test_loss_of_db(self):
        self.remove_owned_fixture();self.db.write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError,"save"):a.check_uninstalled(self.install,self.shortcut,(),self.db,self.dbhash)


if __name__=="__main__":unittest.main(verbosity=2)
