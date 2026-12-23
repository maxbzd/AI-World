"""Optional Linux interoperability receipt, not a Windows installer test. Synthetic closed input only."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def check(source, storage, checker, offline, pack):
    if Path(str(source)+"-wal").exists() and Path(str(source)+"-wal").stat().st_size:
        raise ValueError("close/checkpoint the synthetic source first")
    def cmd(*args):
        return subprocess.check_output(list(map(str,args)),stderr=subprocess.PIPE)
    def read(db):return cmd(sys.executable,"-B",offline,"read","--world",db)
    with tempfile.TemporaryDirectory(prefix="lab188-save-") as temp:
        root=Path(temp);db=root/"original.db";archive=root/"backup.r6";restored=root/"restored.db"
        shutil.copyfile(source,db)
        baseline=read(db)
        options=("--checker",checker,"--pack",pack)
        cmd(sys.executable,"-B",storage,"create",db,archive,*options)
        pin=hashlib.sha256(archive.read_bytes()).hexdigest()
        try:cmd(sys.executable,"-B",storage,"restore",archive,root/"rejected.db","--sha256","0"*64,*options)
        except subprocess.CalledProcessError:pass
        else:raise RuntimeError("wrong pin unexpectedly accepted")
        if (root/"rejected.db").exists():raise RuntimeError("mismatch published a destination")
        cmd(sys.executable,"-B",storage,"restore",archive,restored,"--sha256",pin,*options)
        result=read(restored)
        if result!=baseline:raise RuntimeError("restoration changed the offline reader projection")
        return dict(before_bytes=db.stat().st_size,archive_bytes=archive.stat().st_size,
                    archive_sha256=pin,readback_bytes=len(result),projection_sha256=hashlib.sha256(result).hexdigest(),
                    negative_refused=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("synthetic_world","storage181_py","native_checker","offline184_py","pack"):p.add_argument(key,type=Path)
    a=p.parse_args();print(json.dumps(check(*vars(a).values()),sort_keys=True))
