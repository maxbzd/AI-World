"""Verify a published checkout's pinned files, rerun the experiment and optional #211 shape check."""
from pathlib import Path
import argparse, hashlib, json, subprocess, sys, tempfile
D=Path(__file__).resolve().parent
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--format-dir',type=Path,help='exact #211 lab/mind-benchmark/211 directory')
    args=parser.parse_args()
    manifest=json.loads((D/'manifest.json').read_text())
    files={f['path']:f for f in manifest['files']}
    seen={f.name for f in D.iterdir() if f.is_file() and f.name!='manifest.json'}
    if seen!=set(files):raise SystemExit('manifest inventory mismatch')
    for name in seen:
        data=(D/name).read_bytes()
        if len(data)!=files[name]['bytes'] or hashlib.sha256(data).hexdigest()!=files[name]['sha256']:
            raise SystemExit('manifest mismatch: '+name)
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)
        def call(script,*args,code=0):
            res=subprocess.run([sys.executable,'-B',str(script),*map(str,args)],cwd=D,check=False)
            if res.returncode!=code:raise SystemExit(f'{script}: expected {code}, got {res.returncode}')
        call(D/'run.py',out/'corrupted','--break-access',code=2)
        call(D/'test215.py')
        call(D/'run.py',out/'repeat')
        for name in ('coverage.jsonl','summary.json','memory.jsonl','ablation.json'):
            if (out/'repeat'/name).read_bytes()!=(D/name).read_bytes():raise SystemExit('replay mismatch: '+name)
        if args.format_dir:
            # Bind the actual validator, schema and entry point, not a self-declared version.
            fmt=args.format_dir.resolve()
            for name,digest in json.loads((D/'format-pins.json').read_text()).items():
                if hashlib.sha256((fmt/name).read_bytes()).hexdigest()!=digest:raise SystemExit('different №211 input: '+name)
            call(fmt/'validate','rows','coverage',out/'repeat'/'coverage.jsonl')
            sys.path.insert(0,str(fmt))
            from bench211 import check,schema
            check(schema('manifest'),manifest)
    print('OK: pinned files, negative and positive controls, deterministic replay; timing not compared')
if __name__=='__main__':main()
