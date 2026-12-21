"""Round-trip genuine saves created by an independently built historical CLI. Never uses personal saves."""
import argparse, hashlib, json, subprocess, tempfile
from pathlib import Path
def main():
    p=argparse.ArgumentParser()
    for f in ['old','old_pack','candidate_pack','checker','storage','db']:p.add_argument('--'+f.replace('_','-'),required=True,type=Path,dest=f)
    a=p.parse_args(); cli=lambda args:subprocess.check_output([str(x) for x in args],text=True)
    with tempfile.TemporaryDirectory(prefix='r6-181-legacy-') as tmp:
        d=Path(tmp); dest=d/'world.db';arc=d/'archive.r6'
        common=['--checker',a.checker,'--pack',a.candidate_pack]
        orig=cli([a.old,'report','--db',a.db,'--pack',a.old_pack,'--sample','0'])
        b=json.loads(cli(['python3',a.storage,'create',a.db,arc,*common]))
        r=json.loads(cli(['python3',a.storage,'restore',arc,dest,'--sha256',b['archive_sha256'],*common]))
        restored=cli([a.old,'report','--db',dest,'--pack',a.old_pack,'--sample','0'])
        if orig!=restored or b['replay']!=r['replay']:raise ValueError('source reader or strict replay differs')
        print(json.dumps(dict(legacy_report_sha256=hashlib.sha256(orig.encode()).hexdigest(),events=r['replay']['events'],
           world_digest=r['replay']['world_digest'],clock=r['replay']['clock'],wallet_total=r['replay']['wallet_total'],
           archive_bytes=b['archive_bytes'],world_bytes=b['world_bytes']),sort_keys=True))
if __name__=='__main__':main()
