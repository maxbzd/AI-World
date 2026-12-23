"""Review gates: tracked resource selection and stale local bytes; does not run Windows."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"scripts/windows188"))
import build as b


class Source(unittest.TestCase):
    def test_real_inventory(self):
        sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        files=list(b.resources(ROOT,sha)); names={n for _,n,_ in files}
        self.assertEqual(len(names),len(files))
        self.assertTrue(b.MUST-{b.EXE} <= names)
        self.assertFalse(any("research" in p.relative_to(ROOT).parts for p,_,_ in files))
        cities={n for n in names if n.startswith("viewer/plates/city-")}
        self.assertEqual(cities,{f"viewer/plates/city-{x}.jpg" for x in
             ("berlin","kyiv","lisbon","london","newyork","sanfrancisco","tokyo","warsaw")})

    def test_stale_and_untracked_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"tree";src.mkdir()
            def git(*args):return subprocess.check_output(["git","-C",str(src),*args],text=True)
            git("init","-q")
            req=(b.MUST-{b.EXE})|{f"viewer/plates/city-{n}.jpg" for n in range(8)}
            for name in req:
                key=name.replace("menu/","app/ui/",1) if name.startswith("menu/") else name
                if key=="ПРОЧТИ-МЕНЯ.txt": key="lab/internet-2027/188-windows/GUIDE.txt"
                p=src/key;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"fixture")
            git("add","-A");git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","-qm","fixture")
            sha=git("rev-parse","HEAD").strip()
            private=src/"data/untracked-private.txt";private.write_bytes(b"not shipped")
            exe=root/"fixture";exe.write_bytes(b"fixture")
            names=b.stage(src,sha,exe,root/"a")
            self.assertFalse((root/"a/data/untracked-private.txt").exists())
            (src/"app/ui/menu.js").write_bytes(b"stale bytes")
            with self.assertRaisesRegex(ValueError,"resource bytes differ from git"):
                b.stage(src,sha,exe,root/"b")
            (src/"app/ui/menu.js").write_bytes(b"fixture")
            self.assertEqual(b.stage(src,sha,exe,root/"c"),names)


if __name__=="__main__": unittest.main(verbosity=2)
