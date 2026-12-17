"""Unprivileged reader: emit selected fields only, never raw model output."""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0,str(Path(__file__).resolve().parent))
from smoke207 import CONTRACT_COMMIT

def summary(root):
    p=(root/"ledger.sqlite")
    if not p.is_file() or p.is_symlink():
        raise ValueError("no published ledger")
    with sqlite3.connect("file:"+quote(str(p.resolve()))+"?mode=ro",uri=True) as c:
        row=c.execute("select phase,handoff from run where id=1").fetchone()
    if not row:
        return {"phase":"unused"}
    if row[0] not in ("intent","queued","running","stopped","rejected","complete"):
        raise ValueError("unknown phase")
    out={"phase":row[0]}
    if row[0]=="complete":
        if not row[1] or len(row[1])>8192:
            raise ValueError("invalid receipt")
        r=json.loads(row[1])
        if not (r["fixture_only"] is True and r["external_calls"]==0 and r["gpu_seconds"]==0
                and re.fullmatch("[a-f0-9]{64}",r["bundle_sha256"])):
            raise ValueError("not mock summary")
        if r.get("smoke_contract_commit")!=CONTRACT_COMMIT:
            return {"phase":"rejected","legacy_receipt":True}
        out.update(bundle_sha256=r["bundle_sha256"],fixture_only=True,gpu_seconds=0,quality="not measured")
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("root",type=Path)
    print(json.dumps(summary(p.parse_args().root),sort_keys=True))
