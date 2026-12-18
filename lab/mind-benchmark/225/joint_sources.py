"""Materialize ONLY the four product directories used by the test (not a release/tree merge)."""
from pathlib import Path
import subprocess,tempfile,json,sys,shutil
from fixes import WORLD,MONEY,JOINT
B='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
def main(repo,game,dst):
    dst.mkdir();git=lambda *a,**k:subprocess.check_output(['git','-C',str(repo),*a],**k)
    for n in ('app','core','server'):shutil.copytree(game/n,dst/n)
    for n in ('Cargo.toml','Cargo.lock','data','lab','viewer','providers.toml','scripts','.cargo'):(dst/n).symlink_to(game/n)
    # Desktop assets are fetched from the base by the *HTTP-only* probe; no UI interpretation.
    def blob(rev,p):return git('show',rev+':'+p)
    names=lambda rev:set(git('diff','--name-only',B,rev,'--','app','core','server').decode().splitlines())
    groups=[names(WORLD),names(MONEY)]
    for p in sorted(groups[0]|groups[1]):
        target=dst/p;target.parent.mkdir(parents=True,exist_ok=True)
        if p in groups[0]&groups[1]:
            with tempfile.TemporaryDirectory() as tmp:
                parts=[]
                for n,rev in enumerate([WORLD,B,MONEY]):
                    f=Path(tmp)/str(n);f.write_bytes(blob(rev,p));parts.append(str(f))
                data=subprocess.check_output(['git','merge-file','-p',*parts])
        else:data=blob(WORLD if p in groups[0] else MONEY,p)
        target.write_bytes(data)
    patch=blob(JOINT,'lab/internet-2027/201-world-money/integration.patch')
    subprocess.run(['git','apply','--include=app/**','--include=core/**','--include=server/**','-'],input=patch,cwd=dst,check=True)
    # Verify target blob for every affected patch hunk before using the resulting program.
    import re
    for file,expected in re.findall(rb'diff --git a/(\S+) b/\S+\nindex [a-f0-9]+\.\.([a-f0-9]+)',patch):
        p=file.decode()
        if p.split('/')[0] not in ('app','core','server'):continue
        assert git('hash-object',str(dst/p)).decode().startswith(expected.decode()),p
if __name__=='__main__':main(*(Path(a).resolve() for a in sys.argv[1:]))
