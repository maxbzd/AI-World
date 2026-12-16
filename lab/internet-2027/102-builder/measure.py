"""Compare all native event bytes and metadata. Ignore timings when confirming repeats."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def rows(path, include):
    with sqlite3.connect(f"file:{path}?mode=ro",uri=True) as c:
        seqs = c.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq').fetchall()
        assert [r[0] for r in seqs] == list(range(1,len(seqs)+1))
        events = [r[1:] for r in seqs if include or r[2]!='builder']
        meta = c.execute('SELECT * FROM meta ORDER BY key').fetchall()
        return events, meta


def run(exe, seed):
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/'run'
        command=[exe, str(target), str(seed)]
        peak=None
        if hasattr(os,'wait4') and os.uname().sysname=="Linux":
            with tempfile.TemporaryFile(mode="w+") as output:
                proc=subprocess.Popen(command,stdout=output)
                _,status,usage=os.wait4(proc.pid,0)
                proc.returncode=os.waitstatus_to_exitcode(status)
                assert proc.returncode==0, proc.returncode
                peak=usage.ru_maxrss
                output.seek(0)
                result=output.read()
        else:
            result=subprocess.check_output(command, text=True)
        records=[json.loads(x) for x in result.splitlines()]
        assert len(records)==4
        assert {r["control"] for r in records}=={"a","b","aa","bb"}
        for name in ['a','b']:
            original=rows(target/(name+'.db'),True)
            assert original==rows(target/(name*2+'.db'),True)
        unchanged=rows(target/'a.db',False)
        assert unchanged==rows(target/'b.db',False)
        assert len(unchanged[0])>17
        digest=hashlib.sha256(repr(unchanged).encode()).hexdigest()
        for r in records:
            edited=r['control'].startswith('b')
            assert (r['edits']==10 if edited else r['edits']==0)
            if edited:
                assert r['trace']['wrong_release_abc']==[3,0,0]
                assert r['trace']['overwrites_abc']==[1,1,0]
            r['native_sha256']=digest
            r['combined_maxrss_kib']=peak
            print(json.dumps(r,separators=(',',':')),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('exe')
    ap.add_argument('first',type=int)
    ap.add_argument('count',type=int)
    a=ap.parse_args()
    assert a.count>=1
    for seed in range(a.first,a.first+a.count):
        run(a.exe,seed)
