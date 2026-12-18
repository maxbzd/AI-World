"""Extract three independent immutable inputs, apply only #201's exact UI hunk, test real modules offline."""
from pathlib import Path
import argparse, subprocess, tempfile, json, shutil
WORLD='067411e0072087d9456662ba3dcb443602671e4d'
MONEY='eaa11d08dfc8d720d1219d7a4319d592c604e6a3'
JOINT='546fbfba2aa74ace4287e62b346befdcb820840a'
def main(repo):
    def git(*args,**kw):return subprocess.check_output(['git','-C',str(repo),*args],**kw)
    def src(sha,p):
        obj=git('show',sha+':'+p)
        if git('hash-object','--stdin',input=obj).strip()!=git('rev-parse',sha+':'+p).strip():raise RuntimeError('object mismatch')
        return obj
    with tempfile.TemporaryDirectory(prefix='225-module-') as tmp:
        cwd=Path(tmp);(cwd/'package.json').write_text('{"type":"module"}')
        for name in ('195','201'):
            p=cwd/name/'viewer/app/core';p.mkdir(parents=True)
            for f in ('api','view'):(p/(f+'.js')).write_bytes(src(WORLD,'viewer/app/core/'+f+'.js'))
        (cwd/'money.mjs').write_bytes(src(MONEY,'viewer/app/ui/god-confirmation.js'))
        patch=src(JOINT,'lab/internet-2027/201-world-money/integration.patch')
        subprocess.run(['git','apply','--include=viewer/app/core/api.js','-'],cwd=cwd/'201',input=patch,check=True)
        actual=git('hash-object',str(cwd/'201/viewer/app/core/api.js')).decode().strip()
        assert actual.startswith('e0c9aa6'),actual
        shutil.copy(Path(__file__).with_name('fix_cases.mjs'),cwd/'test.mjs')
        return json.loads(subprocess.check_output(['node','test.mjs'],cwd=cwd))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('repo',type=Path);args=p.parse_args()
    print(json.dumps(main(args.repo.resolve()),ensure_ascii=False,indent=2))
