"""A pre-registered comparison, including real worlds and serialized #102 pages.

Run on a new directory; optional --joint points to a separate build of the
pinned editor plus #103. No downloads. Each process gets a peak RSS (Linux KiB).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from measure import run


def call(binary, directory, seed):
    with tempfile.TemporaryFile() as stream:
        p=subprocess.Popen([binary, directory, str(seed)], stdout=stream)
        _,status,usage=os.wait4(p.pid,0)
        p.returncode=os.waitstatus_to_exitcode(status)
        if p.returncode:
            raise RuntimeError((str(binary), seed, p.returncode))
        stream.seek(0)
        row=json.load(stream)
        row["max_rss_kib"]=usage.ru_maxrss
        return row


def records(path):
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as c:
        rows=c.execute("SELECT t,kind,subject,payload FROM events ORDER BY seq")
        return [tuple(r) for r in rows]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(args, seed):
    root=args.output/str(seed)
    root.mkdir(parents=True)
    base=call(args.bin/"templates103_base",root,seed)
    preview=call(args.bin/"templates103",root,seed)
    plans=root/f"{seed}.plans.json"
    results=run(plans)
    rows=json.loads(plans.read_text())
    assert base.pop("sample")==[r["id"] for r in rows]
    original=records(root/f"{seed}.base.db")
    assert original==records(root/f"{seed}.preview.db")
    report=dict(seed=seed,baseline=base,candidate=preview,
                plans_sha256=digest(plans),scores=results)
    if args.joint:
        joint=call(args.joint,root,seed)
        after=records(root/f"{seed}.joint.db")
        assert [r for r in after if r[1]!="builder"]==original
        entries=[json.loads(r[3]) for r in after if r[1]=="builder"]
        assert len(entries)==joint["builder_events"]==122
        assert joint["pages"]==60 and joint["after_reload"]==61
        # The joint engine must have consumed exactly the 60 proposed bodies.
        for i,row in enumerate(rows):
            creation=entries[2*i]["record"]["request"]
            assert creation["actor"]==row["id"]
            assert creation["action"]["kind"]=="create"
            payload=creation["action"]["payload"]
            assert {k:payload[k] for k in ("route","content")}==row["C"]["payload"]
        report["joint"]=joint
    print(json.dumps(report,ensure_ascii=False,separators=(",",":")),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("require assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("--bin",required=True,type=Path,help="path to examples")
    parser.add_argument("--joint",type=Path,help="optional path to templates103_joint")
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("seed",type=int,nargs="+")
    args=parser.parse_args()
    for seed in args.seed:
        audit(args,seed)
